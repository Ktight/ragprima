package com.example.gateway.auth;

import com.example.gateway.config.GatewayProperties;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.data.redis.core.script.RedisScript;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.List;

/**
 * Redis-backed atomic token bucket shared by every gateway instance.
 *
 * <p>The script uses Redis server time, so node clock skew cannot increase quota.
 * Redis errors propagate to the authentication filter, which fails closed.
 */
@Component
@ConditionalOnProperty(name = "gateway.distributed.enabled", havingValue = "true")
public class RedisTokenBucketRateLimiter implements TenantRateLimiter {

    private static final RedisScript<Long> CONSUME = RedisScript.of("""
            local now = redis.call('TIME')
            local now_ms = now[1] * 1000 + math.floor(now[2] / 1000)
            local capacity = tonumber(ARGV[1])
            local refill_per_ms = capacity / 1000
            local tokens = tonumber(redis.call('HGET', KEYS[1], 'tokens') or capacity)
            local last_ms = tonumber(redis.call('HGET', KEYS[1], 'last_ms') or now_ms)
            tokens = math.min(capacity, tokens + math.max(0, now_ms - last_ms) * refill_per_ms)
            local allowed = 0
            if tokens >= 1 then
              tokens = tokens - 1
              allowed = 1
            end
            redis.call('HSET', KEYS[1], 'tokens', tokens, 'last_ms', now_ms)
            redis.call('PEXPIRE', KEYS[1],
              math.max(2000, math.ceil(2 * capacity / refill_per_ms)))
            return allowed
            """, Long.class);

    private final ReactiveStringRedisTemplate redis;
    private final GatewayProperties props;

    public RedisTokenBucketRateLimiter(
            ReactiveStringRedisTemplate redis,
            GatewayProperties props) {
        this.redis = redis;
        this.props = props;
    }

    @Override
    public Mono<Boolean> tryConsume(String key, int qps) {
        if (qps <= 0) {
            return Mono.just(false);
        }
        String redisKey = props.getDistributed().getKeyPrefix() + ":quota:" + key;
        return redis.execute(CONSUME, List.of(redisKey), List.of(String.valueOf(qps)))
                .single()
                .map(value -> value == 1L)
                .timeout(Duration.ofMillis(props.getDistributed().getRedisTimeoutMs()));
    }
}
