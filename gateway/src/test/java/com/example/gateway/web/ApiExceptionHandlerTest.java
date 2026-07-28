package com.example.gateway.web;

import com.example.gateway.filter.TraceIdFilter;
import com.example.gateway.service.UpstreamClientException;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;

import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertEquals;

class ApiExceptionHandlerTest {

    @Test
    void callerCorrectableUpstreamStatusIsPreserved() {
        MockServerWebExchange exchange = MockServerWebExchange.from(
                MockServerHttpRequest.post("/api/query").build());
        exchange.getAttributes().put(TraceIdFilter.TRACE_ATTR, "trace-123");
        ApiExceptionHandler handler = new ApiExceptionHandler();

        var response = handler.upstreamRejected(
                new UpstreamClientException(409, Map.of("detail", "tenant has no active index")),
                exchange);

        assertEquals(HttpStatus.CONFLICT, response.getStatusCode());
        assertEquals("UPSTREAM_CLIENT_ERROR", response.getBody().code());
        assertEquals("trace-123", response.getBody().traceId());
    }
}
