package com.cisp.analytics;

import java.time.Clock;
import java.time.ZoneOffset;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.context.annotation.Bean;

@SpringBootApplication
public class AnalyticsApplication {
    public static void main(String[] args) {
        var application = new SpringApplication(AnalyticsApplication.class);
        application.addInitializers(context -> PoolBudget.configure(context.getEnvironment()));
        application.run(args);
    }

    @Bean
    Clock reportingClock() {
        return Clock.system(ZoneOffset.ofHours(8));
    }
}
