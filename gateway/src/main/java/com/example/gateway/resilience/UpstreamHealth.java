package com.example.gateway.resilience;

import com.example.gateway.config.GatewayProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

import java.time.Duration;
import java.util.concurrent.atomic.AtomicBoolean;

/**
 * 上游健康探测 (J4, 终极挑战 4: Python OOM 快速感知)。
 *
 * <p>定时探测主/备 Python 集群 /health, 维护可用状态。
 * 主不可用 -> 流量切备用; 皆不可用 -> 走降级通道 (秒级)。
 */
@Component
public class UpstreamHealth {

    private static final Logger log = LoggerFactory.getLogger(UpstreamHealth.class);

    private final GatewayProperties props;
    private final WebClient webClient;

    private final AtomicBoolean primaryUp = new AtomicBoolean(false);
    private final AtomicBoolean secondaryUp = new AtomicBoolean(false);

    public UpstreamHealth(GatewayProperties props, WebClient upstreamWebClient) {
        this.props = props;
        this.webClient = upstreamWebClient;
    }

    @Scheduled(fixedDelayString = "${gateway.health-check.interval-ms:5000}")
    public void probe() {
        primaryUp.set(check(props.getUpstream().getPrimary()));
        secondaryUp.set(check(props.getUpstream().getSecondary()));
        if (!primaryUp.get()) {
            log.warn("主 Python 集群不健康, 将切换备用/降级 (secondaryUp={})", secondaryUp.get());
        }
    }

    private boolean check(String base) {
        try {
            String body = webClient.get()
                    .uri(base + props.getUpstream().getHealthPath())
                    .retrieve()
                    .bodyToMono(String.class)
                    .timeout(Duration.ofMillis(1500))
                    .onErrorReturn("")
                    .block();
            return body != null && !body.isEmpty();
        } catch (Exception e) {
            return false;
        }
    }

    /** 返回当前应路由的上游 base URL; null 表示无可用上游 (走降级)。 */
    public String selectUpstream() {
        if (primaryUp.get()) return props.getUpstream().getPrimary();
        if (secondaryUp.get()) return props.getUpstream().getSecondary();
        return null;
    }

    public boolean isPrimaryUp() { return primaryUp.get(); }
    public boolean isSecondaryUp() { return secondaryUp.get(); }

    // 测试辅助
    public void setPrimaryUp(boolean v) { primaryUp.set(v); }
    public void setSecondaryUp(boolean v) { secondaryUp.set(v); }
}
