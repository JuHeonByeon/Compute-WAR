package kr.rockmed.computewar;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;

/** Exact, scheme/host/effective-port trust boundary. Pure Java for offline tests. */
final class GameOrigin {
    private final String scheme;
    private final String host;
    private final int port;

    private GameOrigin(String scheme, String host, int port) {
        this.scheme = scheme;
        this.host = host;
        this.port = port;
    }

    static GameOrigin parse(String value, boolean debug) throws IllegalArgumentException {
        URI u = uri(value);
        String s = u.getScheme();
        String h = u.getHost();
        String path = u.getRawPath();
        if (s == null || h == null || u.getRawUserInfo() != null ||
                (path != null && !path.isEmpty() && !path.equals("/")) ||
                u.getRawQuery() != null || u.getRawFragment() != null)
            throw new IllegalArgumentException("Origin must not include a path/query/credentials");
        s = s.toLowerCase(Locale.ROOT);
        h = h.toLowerCase(Locale.ROOT);
        int p = effectivePort(s, u.getPort());
        if (p < 1 || p > 65535) throw new IllegalArgumentException("Invalid port");
        if (debug) {
            if (!s.equals("http") || !h.equals("127.0.0.1") || p != 8000)
                throw new IllegalArgumentException("Debug origin must be ADB reverse loopback");
        } else {
            if (!s.equals("https") ||
                    !h.matches("(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?") ||
                    h.endsWith(".localhost") || h.endsWith(".local"))
                throw new IllegalArgumentException("Release origin must be approved HTTPS DNS origin");
        }
        return new GameOrigin(s, h, p);
    }

    boolean allows(String value) {
        try {
            URI u = uri(value);
            String s = u.getScheme();
            String h = u.getHost();
            return s != null && h != null && u.getRawUserInfo() == null &&
                    scheme.equalsIgnoreCase(s) && host.equalsIgnoreCase(h) &&
                    port == effectivePort(s.toLowerCase(Locale.ROOT), u.getPort());
        } catch (IllegalArgumentException e) {
            return false;
        }
    }

    String launchUrl() {
        int defaultPort = scheme.equals("https") ? 443 : 80;
        return scheme + "://" + host + (port == defaultPort ? "" : ":" + port) + "/?client=android";
    }

    private static int effectivePort(String scheme, int specified) {
        if (specified != -1) return specified;
        if ("https".equals(scheme)) return 443;
        if ("http".equals(scheme)) return 80;
        return -1;
    }

    private static URI uri(String value) {
        if (value == null || value.isEmpty()) throw new IllegalArgumentException("Missing origin");
        try { return new URI(value); }
        catch (URISyntaxException e) { throw new IllegalArgumentException("Invalid URL"); }
    }
}
