package com.example.gateway.resilience;

import org.junit.jupiter.api.Test;
import org.springframework.boot.actuate.health.Status;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class UpstreamReadinessHealthIndicatorTest {

    @Test
    void readinessIsDownWhenEveryUpstreamIsDown() {
        UpstreamHealth upstream = mock(UpstreamHealth.class);
        UpstreamReadinessHealthIndicator indicator =
                new UpstreamReadinessHealthIndicator(upstream);

        assertEquals(Status.DOWN, indicator.health().getStatus());
    }

    @Test
    void readinessIsUpWhenSecondaryIsAvailable() {
        UpstreamHealth upstream = mock(UpstreamHealth.class);
        when(upstream.isSecondaryUp()).thenReturn(true);
        UpstreamReadinessHealthIndicator indicator =
                new UpstreamReadinessHealthIndicator(upstream);

        assertEquals(Status.UP, indicator.health().getStatus());
    }
}
