package com.example.gateway.observability;

import org.springframework.stereotype.Component;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.LongAdder;

/** 网关自定义指标 (J5, bg §3.6 SLA)。线程安全计数器, 供 /actuator/gwmetrics 暴露。 */
@Component
public class GatewayMetrics {

    private final Map<String, LongAdder> counters = new ConcurrentHashMap<>();

    public void incr(String key) {
        counters.computeIfAbsent(key, k -> new LongAdder()).increment();
    }

    public long get(String key) {
        LongAdder a = counters.get(key);
        return a == null ? 0 : a.sum();
    }

    public Map<String, Long> snapshot() {
        Map<String, Long> out = new ConcurrentHashMap<>();
        counters.forEach((k, v) -> out.put(k, v.sum()));
        return out;
    }
}
