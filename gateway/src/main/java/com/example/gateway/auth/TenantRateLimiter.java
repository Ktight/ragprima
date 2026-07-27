package com.example.gateway.auth;

import reactor.core.publisher.Mono;

/** Multi-instance-safe tenant quota contract. */
public interface TenantRateLimiter {
    Mono<Boolean> tryConsume(String key, int qps);

    default void reset() {
        // Only the in-memory test/development implementation needs this hook.
    }
}
