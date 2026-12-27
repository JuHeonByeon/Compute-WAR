package kr.rockmed.computewar;

/** Pure Java assertions without Android runtime or external dependencies. */
public final class GameOriginCheck {
    private static int checks;
    private static void check(boolean valid) {
        if (!valid) throw new AssertionError("Origin check " + (checks + 1) + " failed");
        checks++;
    }
    private static void reject(String value, boolean debug) {
        try {
            GameOrigin.parse(value, debug);
            check(false);
        } catch (IllegalArgumentException expected) { check(true); }
    }

    public static void main(String[] args) {
        GameOrigin local = GameOrigin.parse("http://127.0.0.1:8000", true);
        check(local.launchUrl().equals("http://127.0.0.1:8000/?client=android"));
        check(local.allows("http://127.0.0.1:8000/api/v4/state"));
        check(!local.allows("http://127.0.0.1:8080/"));
        check(!local.allows("http://localhost:8000/"));
        check(!local.allows("http://10.0.2.2:8000/"));
        check(!local.allows("https://127.0.0.1:8000/"));
        check(!local.allows("file:///sdcard/test.html"));
        check(!local.allows("content://provider/path"));
        check(!local.allows("javascript:alert(1)"));
        check(!local.allows("intent://127.0.0.1:8000/"));
        check(!local.allows("http://127.0.0.1:8000@evil.example/"));
        check(!local.allows("http://evil@127.0.0.1:8000/"));
        reject("http://localhost:8000", true);
        reject("http://127.0.0.1:8001", true);
        reject("http://127.0.0.1:8000/?client=android", true);
        reject("http://127.0.0.1:8000/path", true);
        GameOrigin https = GameOrigin.parse("https://example.com:443/", false);
        check(https.launchUrl().equals("https://example.com/?client=android"));
        check(https.allows("https://EXAMPLE.com/api/v4/state?cursor=1"));
        check(https.allows("https://example.com:443/"));
        check(!https.allows("https://example.com:444/"));
        check(!https.allows("https://example.com.evil.example/"));
        check(!https.allows("https://sub.example.com/"));
        check(!https.allows("http://example.com/"));
        check(!https.allows("https://example.com@evil.example/"));
        check(!https.allows("https://user@example.com/"));
        check(!https.allows("https://example.com./"));
        check(!https.allows("https://%65xample.com/"));
        check(!https.allows("//example.com/api"));
        GameOrigin customPort = GameOrigin.parse("https://example.com:8443", false);
        check(customPort.launchUrl().equals("https://example.com:8443/?client=android"));
        check(customPort.allows("https://example.com:8443/map"));
        check(!customPort.allows("https://example.com/map"));
        reject(null, false);
        reject("", false);
        reject("http://example.com", false);
        reject("https://127.0.0.1", false);
        reject("https://localhost", false);
        reject("https://game.local", false);
        reject("https://evil.localhost", false);
        reject("https://example.com/?token=secret", false);
        reject("https://user:pass@example.com", false);
        reject("https://example.com#test", false);
        reject("https://example.com/path", false);
        reject("https://example.com:99999", false);
        System.out.println("PASS exact-origin checks: " + checks);
    }
}
