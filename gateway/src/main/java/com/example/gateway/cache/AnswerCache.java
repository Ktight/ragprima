package com.example.gateway.cache;

import reactor.core.publisher.Mono;

import java.util.Map;

/** Shared degradation-cache contract. */
public interface AnswerCache {
    Mono<Void> put(Map<String, Object> request, Map<String, Object> response);

    Mono<Map<String, Object>> get(Map<String, Object> request);
}
