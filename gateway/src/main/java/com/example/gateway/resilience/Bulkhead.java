package com.example.gateway.resilience;

import java.util.concurrent.Semaphore;

/**
 * 信号量隔离舱 (J2, bg §3.4 Bulkhead)。
 *
 * <p>限制核心查询的并发上限, 防止 Python 慢调用堆积拖垮整个网关 (容量保护)。
 * 与 Fail Fast 取舍: 核心查询用 Bulkhead 保留容量排队/快速拒绝; 非核心可直接 Fail Fast。
 */
public class Bulkhead {

    private final Semaphore semaphore;

    public Bulkhead(int maxConcurrent) {
        this.semaphore = new Semaphore(maxConcurrent);
    }

    public boolean tryAcquire() {
        return semaphore.tryAcquire();
    }

    public void release() {
        semaphore.release();
    }

    public int availablePermits() {
        return semaphore.availablePermits();
    }
}
