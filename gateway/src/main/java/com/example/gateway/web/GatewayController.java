package com.example.gateway.web;

import com.example.gateway.config.GatewayProperties;
import com.example.gateway.filter.TraceIdFilter;
import com.example.gateway.service.UpstreamService;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * 跨语言业务入口 (J3, bg §3.6)。
 *
 * <p>网关对外 REST 契约 → 反向代理到 Python 上游 (契约稳定, 后端可换语言):
 * <ul>
 *   <li>POST /api/query        → Python /query      (基础 RAG)</li>
 *   <li>POST /api/agent/query  → Python /agent/query (Agentic)</li>
 * </ul>
 * 租户由 AuthQuotaFilter 注入; traceId 由 TraceIdFilter 生成; 降级由 UpstreamService 保障。
 */
@RestController
@RequestMapping(produces = MediaType.APPLICATION_JSON_VALUE)
public class GatewayController {

    private final UpstreamService upstream;
    private final GatewayProperties props;

    public GatewayController(UpstreamService upstream, GatewayProperties props) {
        this.upstream = upstream;
        this.props = props;
    }

    @PostMapping("/api/query")
    public Mono<Map<String, Object>> query(@RequestBody Map<String, Object> body,
                                           ServerWebExchange exchange) {
        return dispatch(props.getUpstream().getQueryPath(), body, exchange);
    }

    @PostMapping("/api/agent/query")
    public Mono<Map<String, Object>> agentQuery(@RequestBody Map<String, Object> body,
                                                ServerWebExchange exchange) {
        return dispatch(props.getUpstream().getAgentPath(), body, exchange);
    }

    private Mono<Map<String, Object>> dispatch(String path, Map<String, Object> body,
                                               ServerWebExchange exchange) {
        String traceId = (String) exchange.getAttributes().getOrDefault(TraceIdFilter.TRACE_ATTR, "");
        String tenantId = (String) exchange.getAttributes().get("tenantId");
        Map<String, Object> payload = body == null ? new LinkedHashMap<>() : new LinkedHashMap<>(body);
        if (tenantId != null) {
            // JWT claim is authoritative. Never trust a caller-supplied tenant_id.
            payload.put("tenant_id", tenantId);
        }
        return upstream.proxy(path, payload, traceId, tenantId);
    }
}
