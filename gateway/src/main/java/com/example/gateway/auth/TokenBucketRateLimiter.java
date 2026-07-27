package com.example.gateway.auth;

import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 内存令牌桶限流 (J1, bg §3.7 / 终极挑战 3 成本风暴)。
 *
 * <p>按 key (如 tenantId) 独立桶, 每秒按套餐补充令牌; 无令牌则拒绝 (网关返回 429)。
 * 生产换 Redis 分布式令牌桶以支持多网关实例共享配额。
 */
@Component
@ConditionalOnProperty(
        name = "gateway.distributed.enabled",
        havingValue = "false",
        matchIfMissing = true)
public class TokenBucketRateLimiter implements TenantRateLimiter {

    private static final class Bucket {
        double tokens;
        long lastRefillNanos;
        Bucket(double t, long ts) { tokens = t; lastRefillNanos = ts; }
    }

    private final Map<String, Bucket> buckets = new ConcurrentHashMap<>();

    /**
     * 尝试消费 1 个令牌。
     * @param key      限流维度 (tenantId)
     * @param qps      每秒容量与补充速率
     */
    @Override
    public synchronized Mono<Boolean> tryConsume(String key, int qps) {
        long now = System.nanoTime();
        Bucket b = buckets.computeIfAbsent(key, k -> new Bucket(qps, now));
        double elapsedSec = (now - b.lastRefillNanos) / 1_000_000_000.0;
        b.tokens = Math.min(qps, b.tokens + elapsedSec * qps);
        b.lastRefillNanos = now;
        if (b.tokens >= 1.0) {
            b.tokens -= 1.0;
            return Mono.just(true);
        }
        return Mono.just(false);
    }

    @Override
    public void reset() {
        buckets.clear();
    }
}
