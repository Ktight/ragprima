package com.example.gateway.cache;

import com.example.gateway.config.GatewayProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.stereotype.Component;
import reactor.core.publisher.Mono;

import java.time.Duration;
import java.util.Map;

/** Exact-query degradation cache shared across gateway nodes. */
@Component
@ConditionalOnProperty(name = "gateway.distributed.enabled", havingValue = "true")
public class RedisAnswerCache implements AnswerCache {
    private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};

    private final ReactiveStringRedisTemplate redis;
    private final GatewayProperties props;
    private final ObjectMapper mapper;

    public RedisAnswerCache(
            ReactiveStringRedisTemplate redis,
            GatewayProperties props,
            ObjectMapper mapper) {
        this.redis = redis;
        this.props = props;
        this.mapper = mapper;
    }

    @Override
    public Mono<Void> put(Map<String, Object> request, Map<String, Object> response) {
        String key = key(request);
        if (key == null || response == null || Boolean.TRUE.equals(response.get("fallback"))) {
            return Mono.empty();
        }
        return Mono.fromCallable(() -> mapper.writeValueAsString(response))
                .flatMap(json -> redis.opsForValue().set(
                        key,
                        json,
                        Duration.ofSeconds(props.getDistributed().getCacheTtlSeconds())))
                .timeout(Duration.ofMillis(props.getDistributed().getRedisTimeoutMs()))
                .then();
    }

    @Override
    public Mono<Map<String, Object>> get(Map<String, Object> request) {
        String key = key(request);
        if (key == null) {
            return Mono.empty();
        }
        return redis.opsForValue().get(key)
                .timeout(Duration.ofMillis(props.getDistributed().getRedisTimeoutMs()))
                .flatMap(json -> Mono.fromCallable(() -> mapper.readValue(json, MAP_TYPE)));
    }

    private String key(Map<String, Object> request) {
        String suffix = CacheKeys.exactQuery(request);
        return suffix == null
                ? null
                : props.getDistributed().getKeyPrefix() + ":answer:" + suffix;
    }
}
