package com.example.gateway.observability;

import com.example.gateway.resilience.UpstreamHealth;
import com.example.gateway.service.UpstreamService;
import org.springframework.boot.actuate.endpoint.annotation.Endpoint;
import org.springframework.boot.actuate.endpoint.annotation.ReadOperation;
import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 自定义 Actuator 端点 /actuator/gwmetrics (J5, bg §3.6 可观测)。
 * 暴露网关计数器、熔断器状态、上游健康, 便于 SLA 监控与故障定位。
 */
@Component
@Endpoint(id = "gwmetrics")
public class GatewayMetricsEndpoint {

    private final GatewayMetrics metrics;
    private final UpstreamService upstream;
    private final UpstreamHealth health;

    public GatewayMetricsEndpoint(GatewayMetrics metrics, UpstreamService upstream,
                                  UpstreamHealth health) {
        this.metrics = metrics;
        this.upstream = upstream;
        this.health = health;
    }

    @ReadOperation
    public Map<String, Object> read() {
        Map<String, Object> out = new LinkedHashMap<>();
        out.put("counters", metrics.snapshot());
        out.put("circuitState", upstream.getCircuitBreaker().getState().name());
        Map<String, Object> up = new LinkedHashMap<>();
        up.put("primaryUp", health.isPrimaryUp());
        up.put("secondaryUp", health.isSecondaryUp());
        out.put("upstream", up);
        return out;
    }
}
