package com.example.gateway.auth;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** J6: 令牌桶限流自测 (容量、拒绝、按 key 隔离、补充)。 */
class TokenBucketRateLimiterTest {

    @Test
    void allowsUpToCapacityThenRejects() {
        TokenBucketRateLimiter rl = new TokenBucketRateLimiter();
        assertTrue(rl.tryConsume("t1", 2));
        assertTrue(rl.tryConsume("t1", 2));
        assertFalse(rl.tryConsume("t1", 2));   // 桶已空
    }

    @Test
    void bucketsAreIsolatedPerKey() {
        TokenBucketRateLimiter rl = new TokenBucketRateLimiter();
        assertTrue(rl.tryConsume("a", 1));
        assertFalse(rl.tryConsume("a", 1));
        assertTrue(rl.tryConsume("b", 1));     // 另一租户独立配额
    }

    @Test
    void refillsOverTime() throws InterruptedException {
        TokenBucketRateLimiter rl = new TokenBucketRateLimiter();
        assertTrue(rl.tryConsume("x", 10));
        for (int i = 0; i < 9; i++) rl.tryConsume("x", 10);
        assertFalse(rl.tryConsume("x", 10));
        Thread.sleep(150);                     // 补充 ~1.5 令牌
        assertTrue(rl.tryConsume("x", 10));
    }
}
