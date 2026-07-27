package com.example.gateway.service;

import com.example.gateway.config.GatewayProperties;
import com.example.gateway.observability.GatewayMetrics;
import com.example.gateway.resilience.Bulkhead;
import com.example.gateway.resilience.CircuitBreaker;
import com.example.gateway.resilience.UpstreamHealth;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 跨语言上游代理 + 多级降级 (J2/J3/J4, bg §3.4)。
 *
 * <p>调用链护栏顺序: 健康选路 → Bulkhead 信号量隔离 → 熔断器放行判断 →
 * WebClient 非阻塞调用 + 超时踢出 → 失败/熔断 → 多级降级 (主→备→缓存→兜底话术)。
 * 任何情况都返回结构化响应 (含 traceId, 兜底 fallback=true 无源), 网关绝不崩溃 (NFR-J3/J4)。
 */
@Service
public class UpstreamService {

    private static final Logger log = LoggerFactory.getLogger(UpstreamService.class);

    private final GatewayProperties props;
    private final WebClient webClient;
    private final UpstreamHealth health;
    private final GatewayMetrics metrics;
    private final CircuitBreaker circuitBreaker;
    private final Bulkhead bulkhead;

    // 简易语义缓存 (降级链倒数第二级): question -> 最近成功响应
    private final Map<String, Map<String, Object>> answerCache = new LinkedHashMap<>();

    public UpstreamService(GatewayProperties props, WebClient upstreamWebClient,
                           UpstreamHealth health, GatewayMetrics metrics) {
        this.props = props;
        this.webClient = upstreamWebClient;
        this.health = health;
        this.metrics = metrics;
        GatewayProperties.Resilience r = props.getResilience();
        this.circuitBreaker = new CircuitBreaker(
                r.getFailureRateThreshold(), r.getSlowCallRateThreshold(),
                r.getSlowCallDurationMs(), r.getWaitInOpenStateMs(), r.getSlidingWindowSize());
        this.bulkhead = new Bulkhead(r.getBulkheadMaxConcurrent());
    }

    public Mono<Map<String, Object>> proxy(String downstreamPath, Map<String, Object> body,
                                           String traceId, String tenantId) {
        metrics.incr("gw.request.total");

        // Bulkhead: 核心查询并发保护 (容量满 -> 快速拒绝降级, 而非拖垮网关)
        if (!bulkhead.tryAcquire()) {
            metrics.incr("gw.bulkhead.reject");
            log.warn("[{}] Bulkhead 满, 快速降级", traceId);
            return Mono.just(degraded(traceId, "系统繁忙(并发保护), 请稍后重试"));
        }

        // 熔断器: OPEN 时直接降级, 不打下游
        if (!circuitBreaker.allowRequest()) {
            bulkhead.release();
            metrics.incr("gw.circuit.open.reject");
            log.warn("[{}] 熔断器 OPEN, 走降级链", traceId);
            return Mono.just(fallbackChain(downstreamPath, body, traceId));
        }

        String base = health.selectUpstream();
        if (base == null) {
            bulkhead.release();
            metrics.incr("gw.no_upstream");
            return Mono.just(fallbackChain(downstreamPath, body, traceId));
        }

        long start = System.currentTimeMillis();
        return webClient.post()
                .uri(base + downstreamPath)
                .contentType(MediaType.APPLICATION_JSON)
                .header("X-Trace-Id", traceId)
                .header("X-Tenant-Id", tenantId == null ? "" : tenantId)
                .header("X-Internal-Token", props.getUpstream().getInternalToken())
                .bodyValue(body)
                .retrieve()
                .bodyToMono(new org.springframework.core.ParameterizedTypeReference<Map<String, Object>>() {})
                .timeout(Duration.ofMillis(props.getResilience().getSlowCallDurationMs() + 1000))
                .map(resp -> {
                    long elapsed = System.currentTimeMillis() - start;
                    circuitBreaker.onSuccess(elapsed);
                    metrics.incr("gw.upstream.ok");
                    cachePut(body, resp);
                    return resp;
                })
                .onErrorResume(err -> {
                    long elapsed = System.currentTimeMillis() - start;
                    circuitBreaker.onFailure(elapsed);
                    metrics.incr("gw.upstream.error");
                    log.warn("[{}] 上游调用失败({}ms): {}", traceId, elapsed, err.toString());
                    return Mono.just(fallbackChain(downstreamPath, body, traceId));
                })
                .doFinally(s -> bulkhead.release());
    }

    /** 多级降级链: 缓存答案 → 兜底话术 (溯源不丢, 硬降级无源)。 */
    private Map<String, Object> fallbackChain(String path, Map<String, Object> body, String traceId) {
        Map<String, Object> cached = cacheGet(body);
        if (cached != null) {
            metrics.incr("gw.degrade.cache");
            Map<String, Object> resp = new LinkedHashMap<>(cached);
            resp.put("trace_id", traceId);
            resp.put("degraded", true);
            resp.put("degrade_level", "cache");
            return resp;
        }
        metrics.incr("gw.degrade.fallback");
        return degraded(traceId, "系统繁忙, 请稍后重试(已保障不产生不可靠回答)");
    }

    private Map<String, Object> degraded(String traceId, String text) {
        Map<String, Object> resp = new LinkedHashMap<>();
        resp.put("text", text);
        resp.put("confidence", 0.0);
        resp.put("sources", java.util.Collections.emptyList());  // 无源: 权威性优先
        resp.put("trace_id", traceId);
        resp.put("cached", false);
        resp.put("fallback", true);
        resp.put("degraded", true);
        resp.put("degrade_level", "safe_fallback");
        return resp;
    }

    private String cacheKey(Map<String, Object> body) {
        Object q = body == null ? null : body.get("question");
        Object tenant = body == null ? null : body.get("tenant_id");
        return q == null ? null : String.valueOf(tenant) + "\u0000" + q;
    }

    private synchronized void cachePut(Map<String, Object> body, Map<String, Object> resp) {
        String k = cacheKey(body);
        if (k == null || resp == null) return;
        Object fb = resp.get("fallback");
        if (Boolean.TRUE.equals(fb)) return;  // 不缓存兜底
        if (answerCache.size() > 500) {
            answerCache.remove(answerCache.keySet().iterator().next());
        }
        answerCache.put(k, resp);
    }

    private synchronized Map<String, Object> cacheGet(Map<String, Object> body) {
        String k = cacheKey(body);
        return k == null ? null : answerCache.get(k);
    }

    public CircuitBreaker getCircuitBreaker() { return circuitBreaker; }
}
