package com.cisp.analytics;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestHeader;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

@RestController
class TrendController {
    private final TrendService service;
    private final byte[] key;

    private final ReviewPlanner planner;

    TrendController(TrendService service, ReviewPlanner planner, @Value("${analytics.token}") String token) {
        this.planner = planner;
        if (token.isBlank() || token.length() < 32) throw new IllegalArgumentException("Missing service key");
        this.service = service;
        this.key = token.getBytes(StandardCharsets.UTF_8);
    }

    @GetMapping("/internal/trends")
    ResponseEntity<TrendService.Trend> trends(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread, @RequestParam int days) {
        authorize(token, thread);
        if (days != 7 && days != 30) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
        var result = service.load(owner, thread, days)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(result);
    }

    @GetMapping("/internal/review")
    ResponseEntity<ReviewPlanner.Plan> review(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread,
            @RequestParam(defaultValue = "BALANCED") ReviewPlanner.Order order) {
        authorize(token, thread);
        var plan = planner.load(owner, thread, order)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(plan);
    }

    @GetMapping("/internal/review/outlook")
    ResponseEntity<ReviewOutlook> outlook(
            @RequestHeader(value = "X-Analytics-Key", defaultValue = "") String token,
            @RequestHeader("X-Owner-Id") String owner,
            @RequestParam String thread) {
        authorize(token, thread);
        var outlook = planner.outlook(owner, thread)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND));
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).body(outlook);
    }

    private void authorize(String token, String thread) {
        if (!MessageDigest.isEqual(key, token.getBytes(StandardCharsets.UTF_8))) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN);
        }
        if (thread.isBlank() || thread.length() > 64) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST);
        }
    }
}
