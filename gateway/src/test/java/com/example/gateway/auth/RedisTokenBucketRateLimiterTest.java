package com.example.gateway.auth;

import com.example.gateway.cache.RedisAnswerCache;
import com.example.gateway.config.GatewayProperties;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;

import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

@EnabledIfEnvironmentVariable(named = "RAG_TEST_REDIS_PORT", matches = "\\d+")
class RedisTokenBucketRateLimiterTest {

    @Test
    void twoGatewayInstancesShareQuotaAndFallbackCache() {
        int port = Integer.parseInt(System.getenv("RAG_TEST_REDIS_PORT"));
        LettuceConnectionFactory connectionFactory =
                new LettuceConnectionFactory("127.0.0.1", port);
        connectionFactory.afterPropertiesSet();
        try {
            ReactiveStringRedisTemplate redis =
                    new ReactiveStringRedisTemplate(connectionFactory);
            GatewayProperties props = new GatewayProperties();
            props.getDistributed().setEnabled(true);
            props.getDistributed().setKeyPrefix(
                    "ragprima:test:" + UUID.randomUUID());

            TenantRateLimiter gatewayA = new RedisTokenBucketRateLimiter(redis, props);
            TenantRateLimiter gatewayB = new RedisTokenBucketRateLimiter(redis, props);
            assertTrue(gatewayA.tryConsume("tenant-a", 2).block());
            assertTrue(gatewayB.tryConsume("tenant-a", 2).block());
            assertFalse(gatewayA.tryConsume("tenant-a", 2).block());

            RedisAnswerCache cacheA =
                    new RedisAnswerCache(redis, props, new ObjectMapper());
            RedisAnswerCache cacheB =
                    new RedisAnswerCache(redis, props, new ObjectMapper());
            Map<String, Object> request =
                    Map.of("tenant_id", "tenant-a", "question", "shared?");
            cacheA.put(request, Map.of("text", "yes", "fallback", false)).block();
            assertEquals("yes", cacheB.get(request).block().get("text"));
        } finally {
            connectionFactory.destroy();
        }
    }
}
