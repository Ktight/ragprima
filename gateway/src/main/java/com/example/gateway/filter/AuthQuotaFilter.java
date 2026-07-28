package com.example.gateway.filter;

import com.example.gateway.auth.JwtService;
import com.example.gateway.auth.TenantRateLimiter;
import com.example.gateway.config.GatewayProperties;
import com.example.gateway.observability.GatewayMetrics;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.Ordered;
import org.springframework.core.io.buffer.DataBuffer;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

import java.nio.charset.StandardCharsets;

/**
 * 鉴权 + 多租户注入 + 配额限流过滤器 (J1, bg §3.7 / 终极挑战 3)。
 *
 * <p>顺序: 仅对 /api/** 生效 → 校验 JWT (缺失/非法/过期 401) → 提取 tenantId/plan →
 * 注入 X-Tenant-Id 下游头 (强制租户隔离) → 按 plan 令牌桶限流 (超限 429)。
 * 在 TraceIdFilter 之后执行。
 */
@Component
public class AuthQuotaFilter implements WebFilter, Ordered {

    private static final Logger log = LoggerFactory.getLogger(AuthQuotaFilter.class);
    public static final String TENANT_HEADER = "X-Tenant-Id";

    private final GatewayProperties props;
    private final JwtService jwtService;
    private final TenantRateLimiter rateLimiter;
    private final GatewayMetrics metrics;

    public AuthQuotaFilter(GatewayProperties props, JwtService jwtService,
                           TenantRateLimiter rateLimiter, GatewayMetrics metrics) {
        this.props = props;
        this.jwtService = jwtService;
        this.rateLimiter = rateLimiter;
        this.metrics = metrics;
    }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
        String path = exchange.getRequest().getPath().value();
        if (!path.startsWith("/api/") || !props.getAuth().isEnabled()) {
            return chain.filter(exchange);  // 非业务路径 (actuator 等) 放行
        }

        String auth = exchange.getRequest().getHeaders().getFirst("Authorization");
        if (auth == null || !auth.startsWith("Bearer ")) {
            metrics.incr("gw.auth.missing");
            return deny(exchange, HttpStatus.UNAUTHORIZED, "AUTH_REQUIRED",
                    "缺少或非法的鉴权令牌");
        }

        JwtService.AuthContext ctx;
        try {
            ctx = jwtService.parse(auth.substring(7));
        } catch (Exception e) {
            metrics.incr("gw.auth.invalid");
            log.warn("JWT 校验失败: {}", e.getMessage());
            return deny(exchange, HttpStatus.UNAUTHORIZED, "AUTH_INVALID",
                    "令牌无效或已过期");
        }

        int qps = "pro".equalsIgnoreCase(ctx.plan())
                ? props.getQuota().getProQps() : props.getQuota().getFreeQps();
        return rateLimiter.tryConsume(ctx.tenantId(), qps)
                .onErrorResume(error -> {
                    metrics.incr("gw.quota.backend_error");
                    log.error("配额存储不可用，按失败关闭策略拒绝请求", error);
                    return deny(exchange, HttpStatus.SERVICE_UNAVAILABLE, "QUOTA_UNAVAILABLE",
                            "配额服务暂不可用，请稍后重试")
                            .then(Mono.<Boolean>empty());
                })
                .flatMap(allowed -> {
                    if (!allowed) {
                        metrics.incr("gw.quota.reject");
                        return deny(exchange, HttpStatus.TOO_MANY_REQUESTS, "RATE_LIMITED",
                                "请求过于频繁，已达到套餐配额上限");
                    }
                    // JWT tenant always replaces any caller-supplied tenant header.
                    var mutated = exchange.getRequest().mutate()
                            .header(TENANT_HEADER, ctx.tenantId())
                            .build();
                    exchange.getAttributes().put("tenantId", ctx.tenantId());
                    exchange.getAttributes().put("plan", ctx.plan());
                    metrics.incr("gw.auth.ok");
                    return chain.filter(exchange.mutate().request(mutated).build());
                });
    }

    private Mono<Void> deny(
            ServerWebExchange exchange,
            HttpStatus status,
            String code,
            String msg) {
        ServerHttpResponse resp = exchange.getResponse();
        resp.setStatusCode(status);
        resp.getHeaders().setContentType(MediaType.APPLICATION_JSON);
        String traceId = (String) exchange.getAttributes()
                .getOrDefault(TraceIdFilter.TRACE_ATTR, "");
        String body = "{\"code\":\"" + code + "\",\"error\":\"" + msg
                + "\",\"status\":" + status.value() + ",\"trace_id\":\""
                + traceId + "\",\"fallback\":true}";
        DataBuffer buf = resp.bufferFactory().wrap(body.getBytes(StandardCharsets.UTF_8));
        return resp.writeWith(Mono.just(buf));
    }

    @Override
    public int getOrder() {
        return Ordered.HIGHEST_PRECEDENCE + 10;  // 在 TraceIdFilter 之后
    }
}
