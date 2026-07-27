package com.example.gateway.web;

import com.example.gateway.config.GatewayProperties;
import com.example.gateway.service.UpstreamService;
import org.junit.jupiter.api.Test;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class GatewayControllerTenantTest {

    @Test
    void jwtTenantAlwaysOverridesBodyTenant() {
        UpstreamService upstream = mock(UpstreamService.class);
        when(upstream.proxy(anyString(), any(), anyString(), anyString()))
                .thenAnswer(invocation -> Mono.just(invocation.getArgument(1)));

        GatewayController controller = new GatewayController(upstream, new GatewayProperties());
        MockServerWebExchange exchange = MockServerWebExchange.from(
                MockServerHttpRequest.post("/api/query").build());
        exchange.getAttributes().put("tenantId", "trusted-tenant");

        Map<String, Object> response = controller.query(
                Map.of("question", "q", "tenant_id", "attacker-tenant"),
                exchange).block();

        assertEquals("trusted-tenant", response.get("tenant_id"));
    }
}
