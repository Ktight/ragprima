package com.example.gateway.web;

import com.example.gateway.auth.JwtService;
import com.example.gateway.auth.TokenBucketRateLimiter;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.test.web.reactive.server.WebTestClient;

import java.util.Map;

import static org.springframework.boot.test.context.SpringBootTest.WebEnvironment.RANDOM_PORT;

/**
 * J6: 网关端到端自测 (WebTestClient)。
 * 无真实 Python 上游, 故业务请求应优雅降级 (fallback=true), 验证网关绝不崩溃。
 */
@SpringBootTest(webEnvironment = RANDOM_PORT)
class GatewayIntegrationTest {

    @Autowired WebTestClient client;
    @Autowired JwtService jwtService;
    @Autowired TokenBucketRateLimiter rateLimiter;

    @BeforeEach
    void reset() {
        rateLimiter.reset();
    }

    private String token(String tenant, String plan) {
        return "Bearer " + jwtService.issue("u", tenant, plan, 60_000);
    }

    @Test
    void missingTokenReturns401() {
        client.post().uri("/api/query")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("question", "hi"))
                .exchange()
                .expectStatus().isUnauthorized();
    }

    @Test
    void invalidTokenReturns401() {
        client.post().uri("/api/query")
                .header("Authorization", "Bearer not-a-jwt")
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("question", "hi"))
                .exchange()
                .expectStatus().isUnauthorized();
    }

    @Test
    void validTokenDegradesGracefullyWhenUpstreamDown() {
        client.post().uri("/api/query")
                .header("Authorization", token("tenantA", "pro"))
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("question", "什么是保修期"))
                .exchange()
                .expectStatus().isOk()
                .expectHeader().exists("X-Trace-Id")
                .expectBody()
                .jsonPath("$.fallback").isEqualTo(true)
                .jsonPath("$.sources").isArray();
    }

    @Test
    void quotaExceededReturns429ForFreePlan() {
        String t = token("tenantFree", "free");   // free-qps=2
        for (int i = 0; i < 2; i++) {
            client.post().uri("/api/query")
                    .header("Authorization", t)
                    .contentType(MediaType.APPLICATION_JSON)
                    .bodyValue(Map.of("question", "q" + i))
                    .exchange().expectStatus().isOk();
        }
        client.post().uri("/api/query")
                .header("Authorization", t)
                .contentType(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("question", "q3"))
                .exchange()
                .expectStatus().isEqualTo(HttpStatus.TOO_MANY_REQUESTS);
    }

    @Test
    void healthEndpointIsPublic() {
        client.get().uri("/actuator/health")
                .exchange()
                .expectStatus().isOk();
    }
}
