package com.example.gateway.filter;

import com.example.gateway.auth.JwtService;
import com.example.gateway.auth.TenantRateLimiter;
import com.example.gateway.config.GatewayProperties;
import com.example.gateway.observability.GatewayMetrics;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class AuthQuotaFilterTest {

    @Test
    void quotaBackendFailureReturns503WithoutCallingDownstream() {
        GatewayProperties props = new GatewayProperties();
        JwtService jwt = mock(JwtService.class);
        when(jwt.parse("valid")).thenReturn(
                new JwtService.AuthContext("user", "tenant-a", "pro"));
        TenantRateLimiter limiter = mock(TenantRateLimiter.class);
        when(limiter.tryConsume("tenant-a", props.getQuota().getProQps()))
                .thenReturn(Mono.error(new IllegalStateException("redis unavailable")));
        WebFilterChain chain = mock(WebFilterChain.class);
        AuthQuotaFilter filter =
                new AuthQuotaFilter(props, jwt, limiter, new GatewayMetrics());
        MockServerWebExchange exchange = MockServerWebExchange.from(
                MockServerHttpRequest.post("/api/query")
                        .header("Authorization", "Bearer valid")
                        .build());

        filter.filter(exchange, chain).block();

        assertEquals(HttpStatus.SERVICE_UNAVAILABLE, exchange.getResponse().getStatusCode());
        assertTrue(exchange.getResponse().getBodyAsString().block()
                .contains("\"code\":\"QUOTA_UNAVAILABLE\""));
        verifyNoInteractions(chain);
    }
}
