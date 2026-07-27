package com.example.gateway.resilience;

import java.util.ArrayDeque;
import java.util.Deque;

/**
 * 轻量熔断器 (J2, bg §3.4 / 终极挑战 4)。
 *
 * <p>基于滑动窗口统计失败率与慢调用率, 超阈值 OPEN; 冷却后进入 HALF_OPEN 探测,
 * 成功则 CLOSED, 失败则重新 OPEN。用于 Python 假死/OOM 时快速隔离, 保护网关。
 * (等价 Resilience4j COUNT_BASED 窗口; 自研以保证离线可运行且可单测。)
 */
public class CircuitBreaker {

    public enum State { CLOSED, OPEN, HALF_OPEN }

    private final float failureRateThreshold;   // %
    private final float slowCallRateThreshold;  // %
    private final long slowCallDurationMs;
    private final long waitInOpenStateMs;
    private final int windowSize;

    private final Deque<Boolean> failures = new ArrayDeque<>();
    private final Deque<Boolean> slows = new ArrayDeque<>();

    private volatile State state = State.CLOSED;
    private volatile long openedAt = 0L;

    public CircuitBreaker(float failureRateThreshold, float slowCallRateThreshold,
                          long slowCallDurationMs, long waitInOpenStateMs, int windowSize) {
        this.failureRateThreshold = failureRateThreshold;
        this.slowCallRateThreshold = slowCallRateThreshold;
        this.slowCallDurationMs = slowCallDurationMs;
        this.waitInOpenStateMs = waitInOpenStateMs;
        this.windowSize = windowSize;
    }

    /** 调用前询问是否放行。OPEN 冷却结束转 HALF_OPEN 放行一次探测。 */
    public synchronized boolean allowRequest() {
        if (state == State.OPEN) {
            if (System.currentTimeMillis() - openedAt >= waitInOpenStateMs) {
                state = State.HALF_OPEN;
                return true;
            }
            return false;
        }
        return true;
    }

    public synchronized void onSuccess(long elapsedMs) {
        record(false, elapsedMs >= slowCallDurationMs);
        if (state == State.HALF_OPEN) {
            reset();
        } else {
            evaluate();
        }
    }

    public synchronized void onFailure(long elapsedMs) {
        record(true, elapsedMs >= slowCallDurationMs);
        if (state == State.HALF_OPEN) {
            trip();
        } else {
            evaluate();
        }
    }

    private void record(boolean failed, boolean slow) {
        failures.addLast(failed);
        slows.addLast(slow);
        if (failures.size() > windowSize) failures.removeFirst();
        if (slows.size() > windowSize) slows.removeFirst();
    }

    private void evaluate() {
        if (failures.size() < windowSize) return;  // 窗口未满不判定
        if (rate(failures) >= failureRateThreshold || rate(slows) >= slowCallRateThreshold) {
            trip();
        }
    }

    private float rate(Deque<Boolean> d) {
        if (d.isEmpty()) return 0f;
        long hit = d.stream().filter(Boolean::booleanValue).count();
        return 100f * hit / d.size();
    }

    private void trip() {
        state = State.OPEN;
        openedAt = System.currentTimeMillis();
    }

    private void reset() {
        state = State.CLOSED;
        failures.clear();
        slows.clear();
    }

    public State getState() { return state; }
}
