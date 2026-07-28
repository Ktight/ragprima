package com.example.gateway.config;

import jakarta.validation.Valid;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;
import org.springframework.validation.annotation.Validated;

/** 网关自定义配置绑定 (application.yml 的 gateway.* )。 */
@Component("ragGatewayProperties")
@ConfigurationProperties(prefix = "gateway")
@Validated
public class GatewayProperties {

    @Valid
    private Upstream upstream = new Upstream();
    @Valid
    private Auth auth = new Auth();
    @Valid
    private Quota quota = new Quota();
    @Valid
    private Resilience resilience = new Resilience();
    @Valid
    private HealthCheck healthCheck = new HealthCheck();
    @Valid
    private Distributed distributed = new Distributed();

    public static class Upstream {
        @NotBlank
        private String primary = "http://127.0.0.1:8000";
        @NotBlank
        private String secondary = "http://127.0.0.1:8001";
        @NotBlank
        private String healthPath = "/health";
        @NotBlank
        private String queryPath = "/query";
        @NotBlank
        private String agentPath = "/agent/query";
        @Size(min = 32, message = "gateway.upstream.internal-token must contain at least 32 characters")
        private String internalToken = "";

        public String getPrimary() { return primary; }
        public void setPrimary(String v) { this.primary = v; }
        public String getSecondary() { return secondary; }
        public void setSecondary(String v) { this.secondary = v; }
        public String getHealthPath() { return healthPath; }
        public void setHealthPath(String v) { this.healthPath = v; }
        public String getQueryPath() { return queryPath; }
        public void setQueryPath(String v) { this.queryPath = v; }
        public String getAgentPath() { return agentPath; }
        public void setAgentPath(String v) { this.agentPath = v; }
        public String getInternalToken() { return internalToken; }
        public void setInternalToken(String v) { this.internalToken = v; }
    }

    public static class Auth {
        private boolean enabled = true;
        private String secret = "";

        public boolean isEnabled() { return enabled; }
        public void setEnabled(boolean v) { this.enabled = v; }
        public String getSecret() { return secret; }
        public void setSecret(String v) { this.secret = v; }
    }

    public static class Quota {
        @Min(1)
        private int freeQps = 2;
        @Min(1)
        private int proQps = 20;

        public int getFreeQps() { return freeQps; }
        public void setFreeQps(int v) { this.freeQps = v; }
        public int getProQps() { return proQps; }
        public void setProQps(int v) { this.proQps = v; }
    }

    public static class Resilience {
        @DecimalMin("1")
        @DecimalMax("100")
        private float failureRateThreshold = 50;
        @DecimalMin("1")
        @DecimalMax("100")
        private float slowCallRateThreshold = 80;
        @Min(100)
        private long slowCallDurationMs = 2000;
        @Min(100)
        private long waitInOpenStateMs = 5000;
        @Min(2)
        private int slidingWindowSize = 10;
        @Min(1)
        private int bulkheadMaxConcurrent = 50;

        public float getFailureRateThreshold() { return failureRateThreshold; }
        public void setFailureRateThreshold(float v) { this.failureRateThreshold = v; }
        public float getSlowCallRateThreshold() { return slowCallRateThreshold; }
        public void setSlowCallRateThreshold(float v) { this.slowCallRateThreshold = v; }
        public long getSlowCallDurationMs() { return slowCallDurationMs; }
        public void setSlowCallDurationMs(long v) { this.slowCallDurationMs = v; }
        public long getWaitInOpenStateMs() { return waitInOpenStateMs; }
        public void setWaitInOpenStateMs(long v) { this.waitInOpenStateMs = v; }
        public int getSlidingWindowSize() { return slidingWindowSize; }
        public void setSlidingWindowSize(int v) { this.slidingWindowSize = v; }
        public int getBulkheadMaxConcurrent() { return bulkheadMaxConcurrent; }
        public void setBulkheadMaxConcurrent(int v) { this.bulkheadMaxConcurrent = v; }
    }

    public static class HealthCheck {
        @Min(250)
        private long intervalMs = 5000;
        public long getIntervalMs() { return intervalMs; }
        public void setIntervalMs(long v) { this.intervalMs = v; }
    }

    public static class Distributed {
        private boolean enabled = false;
        @NotBlank
        private String keyPrefix = "ragprima:gateway";
        @Min(100)
        private long redisTimeoutMs = 500;
        @Min(1)
        private long cacheTtlSeconds = 300;

        public boolean isEnabled() { return enabled; }
        public void setEnabled(boolean v) { this.enabled = v; }
        public String getKeyPrefix() { return keyPrefix; }
        public void setKeyPrefix(String v) { this.keyPrefix = v; }
        public long getRedisTimeoutMs() { return redisTimeoutMs; }
        public void setRedisTimeoutMs(long v) { this.redisTimeoutMs = v; }
        public long getCacheTtlSeconds() { return cacheTtlSeconds; }
        public void setCacheTtlSeconds(long v) { this.cacheTtlSeconds = v; }
    }

    public Upstream getUpstream() { return upstream; }
    public void setUpstream(Upstream v) { this.upstream = v; }
    public Auth getAuth() { return auth; }
    public void setAuth(Auth v) { this.auth = v; }
    public Quota getQuota() { return quota; }
    public void setQuota(Quota v) { this.quota = v; }
    public Resilience getResilience() { return resilience; }
    public void setResilience(Resilience v) { this.resilience = v; }
    public HealthCheck getHealthCheck() { return healthCheck; }
    public void setHealthCheck(HealthCheck v) { this.healthCheck = v; }
    public Distributed getDistributed() { return distributed; }
    public void setDistributed(Distributed v) { this.distributed = v; }
}
