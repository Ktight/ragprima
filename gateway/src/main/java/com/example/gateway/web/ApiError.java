package com.example.gateway.web;

import com.fasterxml.jackson.annotation.JsonProperty;

/** Stable public error envelope consumed by the web console and API clients. */
public record ApiError(
        String code,
        String error,
        int status,
        @JsonProperty("trace_id") String traceId,
        boolean fallback
) {
}
