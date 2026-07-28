package com.example.gateway.resilience;

import org.springframework.boot.actuate.health.Health;
import org.springframework.boot.actuate.health.HealthIndicator;
import org.springframework.stereotype.Component;

/**
 * Keeps process liveness independent from traffic readiness. A gateway with no
 * healthy RAG upstream may stay alive for diagnostics, but must not receive new traffic.
 */
@Component("upstreamReadinessHealthIndicator")
public class UpstreamReadinessHealthIndicator implements HealthIndicator {

    private final UpstreamHealth upstreamHealth;

    public UpstreamReadinessHealthIndicator(UpstreamHealth upstreamHealth) {
        this.upstreamHealth = upstreamHealth;
    }

    @Override
    public Health health() {
        boolean primary = upstreamHealth.isPrimaryUp();
        boolean secondary = upstreamHealth.isSecondaryUp();
        Health.Builder builder = (primary || secondary)
                ? Health.up()
                : Health.down().withDetail("reason", "no healthy RAG upstream");
        return builder
                .withDetail("primary", primary)
                .withDetail("secondary", secondary)
                .build();
    }
}
