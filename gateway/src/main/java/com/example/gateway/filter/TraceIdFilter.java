package com.example.gateway.filter;

import org.slf4j.MDC;
import org.springframework.core.Ordered;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

import java.util.UUID;
import java.util.regex.Pattern;

/**
 * 全链路 TraceId 过滤器 (J3, bg §3.6)。
 *
 * <p>网关入口生成/透传 {@code X-Trace-Id}: 请求无则生成 UUID, 注入下游请求头 (透传至 Python),
 * 并回填响应头; 便于 "网关→路由→检索→LLM" 全链路血缘。最高优先级, 先于鉴权执行。
 */
@Component
public class TraceIdFilter implements WebFilter, Ordered {

    public static final String TRACE_HEADER = "X-Trace-Id";
    public static final String TRACE_ATTR = "traceId";
    private static final Pattern SAFE_TRACE_ID =
            Pattern.compile("^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$");

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
        String traceId = exchange.getRequest().getHeaders().getFirst(TRACE_HEADER);
        if (traceId == null || !SAFE_TRACE_ID.matcher(traceId).matches()) {
            traceId = UUID.randomUUID().toString();
        }
        final String tid = traceId;

        ServerHttpRequest mutated = exchange.getRequest().mutate()
                .header(TRACE_HEADER, tid)
                .build();
        exchange.getAttributes().put(TRACE_ATTR, tid);
        exchange.getResponse().getHeaders().set(TRACE_HEADER, tid);

        MDC.put(TRACE_ATTR, tid);
        return chain.filter(exchange.mutate().request(mutated).build())
                .doFinally(s -> MDC.remove(TRACE_ATTR));
    }

    @Override
    public int getOrder() {
        return Ordered.HIGHEST_PRECEDENCE;
    }
}
