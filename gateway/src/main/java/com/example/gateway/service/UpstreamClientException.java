package com.example.gateway.service;

import java.util.Map;

/** A caller-correctable 4xx returned by the RAG service; never triggers fallback. */
public class UpstreamClientException extends RuntimeException {

    private final int status;
    private final Map<String, Object> responseBody;

    public UpstreamClientException(int status, Map<String, Object> responseBody) {
        super("RAG upstream rejected the request with status " + status);
        this.status = status;
        this.responseBody = Map.copyOf(responseBody);
    }

    public int getStatus() {
        return status;
    }

    public String publicMessage() {
        Object detail = responseBody.getOrDefault("detail", responseBody.get("error"));
        if (detail == null) {
            return "上游拒绝了请求";
        }
        String message = String.valueOf(detail);
        return message.length() <= 256 ? message : message.substring(0, 256);
    }
}
