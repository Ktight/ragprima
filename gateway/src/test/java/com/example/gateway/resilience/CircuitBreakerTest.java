package com.example.gateway.resilience;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

/** J6: 熔断器状态机自测 (CLOSED→OPEN→HALF_OPEN→CLOSED/OPEN)。 */
class CircuitBreakerTest {

    @Test
    void tripsToOpenWhenFailureRateExceeded() {
        CircuitBreaker cb = new CircuitBreaker(50, 80, 2000, 5000, 10);
        assertEquals(CircuitBreaker.State.CLOSED, cb.getState());
        for (int i = 0; i < 6; i++) cb.onFailure(10);   // 6/10 = 60% > 50%
        for (int i = 0; i < 4; i++) cb.onSuccess(10);
        assertEquals(CircuitBreaker.State.OPEN, cb.getState());
        assertFalse(cb.allowRequest());
    }

    @Test
    void stayClosedBelowThresholdAndWindowNotFull() {
        CircuitBreaker cb = new CircuitBreaker(50, 80, 2000, 5000, 10);
        for (int i = 0; i < 4; i++) cb.onFailure(10);   // 窗口未满不判定
        assertEquals(CircuitBreaker.State.CLOSED, cb.getState());
    }

    @Test
    void halfOpenRecoversToClosedOnSuccess() throws InterruptedException {
        CircuitBreaker cb = new CircuitBreaker(50, 80, 2000, 100, 10);
        for (int i = 0; i < 10; i++) cb.onFailure(10);
        assertEquals(CircuitBreaker.State.OPEN, cb.getState());
        Thread.sleep(120);
        assertTrue(cb.allowRequest());                  // 进入 HALF_OPEN
        assertEquals(CircuitBreaker.State.HALF_OPEN, cb.getState());
        cb.onSuccess(10);
        assertEquals(CircuitBreaker.State.CLOSED, cb.getState());
    }

    @Test
    void slowCallsAlsoTrip() {
        CircuitBreaker cb = new CircuitBreaker(101, 80, 2000, 5000, 10);
        for (int i = 0; i < 9; i++) cb.onSuccess(3000); // 慢调用 90% > 80%
        cb.onSuccess(3000);
        assertEquals(CircuitBreaker.State.OPEN, cb.getState());
    }
}
