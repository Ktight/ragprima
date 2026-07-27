package com.example.gateway;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableScheduling;

/**
 * 阶段三: 领域知识库 RAG 系统 Java 高可用接入网关。
 *
 * <p>职责 (bg §2.1 接入与高可用层): 鉴权、多租户注入、配额限流、
 * 熔断/超时/降级、全链路 TraceId 透传, 反向代理到 Python AI 上游。
 * 全程 WebFlux 非阻塞, 避免 Python GIL 拖垮网关线程池。
 */
@SpringBootApplication
@EnableScheduling
public class GatewayApplication {
    public static void main(String[] args) {
        SpringApplication.run(GatewayApplication.class, args);
    }
}
