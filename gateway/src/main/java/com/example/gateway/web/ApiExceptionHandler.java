package com.example.gateway.web;

import com.example.gateway.filter.TraceIdFilter;
import com.example.gateway.service.UpstreamClientException;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.support.WebExchangeBindException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.ServerWebInputException;

/** Converts client input failures into a stable, non-leaking API error contract. */
@RestControllerAdvice
public class ApiExceptionHandler {

    @ExceptionHandler(UpstreamClientException.class)
    public ResponseEntity<ApiError> upstreamRejected(
            UpstreamClientException exception,
            ServerWebExchange exchange) {
        HttpStatus status = HttpStatus.resolve(exception.getStatus());
        if (status == null || !status.is4xxClientError()) {
            status = HttpStatus.BAD_REQUEST;
        }
        return response(status, "UPSTREAM_CLIENT_ERROR",
                exception.publicMessage(), exchange);
    }

    @ExceptionHandler(WebExchangeBindException.class)
    public ResponseEntity<ApiError> invalidRequest(
            WebExchangeBindException ignored,
            ServerWebExchange exchange) {
        return response(HttpStatus.BAD_REQUEST, "INVALID_REQUEST",
                "请求参数不符合接口约束", exchange);
    }

    @ExceptionHandler(ServerWebInputException.class)
    public ResponseEntity<ApiError> malformedRequest(
            ServerWebInputException ignored,
            ServerWebExchange exchange) {
        return response(HttpStatus.BAD_REQUEST, "MALFORMED_JSON",
                "请求体不是有效的 JSON 或包含未知字段", exchange);
    }

    private ResponseEntity<ApiError> response(
            HttpStatus status,
            String code,
            String message,
            ServerWebExchange exchange) {
        String traceId = (String) exchange.getAttributes()
                .getOrDefault(TraceIdFilter.TRACE_ATTR, "");
        return ResponseEntity.status(status)
                .body(new ApiError(code, message, status.value(), traceId, false));
    }
}
