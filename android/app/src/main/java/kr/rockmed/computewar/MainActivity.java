package kr.rockmed.computewar;

import android.annotation.SuppressLint;
import android.annotation.TargetApi;
import android.app.Activity;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.http.SslError;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.webkit.GeolocationPermissions;
import android.webkit.CookieManager;
import android.webkit.PermissionRequest;
import android.webkit.RenderProcessGoneDetail;
import android.webkit.SafeBrowsingResponse;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
import android.webkit.ServiceWorkerWebSettings;
import android.webkit.SslErrorHandler;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import android.window.OnBackInvokedCallback;
import android.window.OnBackInvokedDispatcher;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

/**
 * Private local Android game client. The only network origin in a debug build
 * is ADB-reversed device loopback. A release variant requires an approved
 * owned HTTPS origin; there are no arbitrary URLs, native bridges, background
 * services, file access, device fingerprinting, payments, or compute jobs.
 */
public final class MainActivity extends Activity {
    private static final String ANDROID_MARKER = "ComputeWarAndroid/4.0";
    private static final long LOAD_TIMEOUT_MS = 30_000L;

    private FrameLayout root;
    private FrameLayout content;
    private WebView webView;
    private ScrollView errorOverlay;
    private LinearLayout errorContent;
    private LinearLayout errorCard;
    private TextView errorTitle;
    private TextView errorBody;
    private Button retry;
    private ScrollView loadingOverlay;
    private LinearLayout loadingContent;
    private ProgressBar spinner;
    private TextView loadingText;
    private GameOrigin origin;
    private boolean mainFailed;
    private boolean destroyed;
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final Runnable loadTimeout = () -> {
        if (!destroyed && loadingOverlay != null && loadingOverlay.getVisibility() == View.VISIBLE) {
            if (webView != null) webView.stopLoading();
            showError(R.string.network_title, networkBody(), true);
        }
    };
    private Object backCallback;

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        configureWindow();
        createLayout();
        WebView.setWebContentsDebuggingEnabled(false);
        // BuildConfig is the only source of origin. Do not accept launch intents.
        try {
            origin = GameOrigin.parse(BuildConfig.GAME_ORIGIN, BuildConfig.DEBUG);
        } catch (IllegalArgumentException invalid) {
            showError(R.string.config_title, R.string.config_body, false);
            return;
        }
        disableServiceWorkerNetwork();
        if (Build.VERSION.SDK_INT >= 33) {
            backCallback = BackApi33.register(this, this::handleBack);
        }
        loadGame();
    }

    private void configureWindow() {
        getWindow().setStatusBarColor(Color.TRANSPARENT);
        getWindow().setNavigationBarColor(Color.TRANSPARENT);
        if (Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_LAYOUT_STABLE |
                    View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN |
                    View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION);
        }
    }

    private int dp(float value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private int color(int id) { return getColor(id); }

    private GradientDrawable background(int color, int radiusDp, int stroke) {
        GradientDrawable d = new GradientDrawable();
        d.setColor(color);
        d.setCornerRadius(dp(radiusDp));
        if (stroke != 0) d.setStroke(dp(1), stroke);
        return d;
    }

    private TextView text(int textId, int sizeSp, int tint) {
        TextView t = new TextView(this);
        t.setText(textId);
        t.setTextSize(sizeSp);
        t.setTextColor(tint);
        t.setGravity(Gravity.CENTER);
        t.setLineSpacing(dp(3), 1.0f);
        return t;
    }

    private void createLayout() {
        root = new FrameLayout(this);
        root.setBackgroundColor(color(R.color.cw_bg));
        root.setOnApplyWindowInsetsListener((v, insets) -> {
            if (Build.VERSION.SDK_INT >= 30) {
                android.graphics.Insets i = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() |
                                WindowInsets.Type.ime());
                v.setPadding(i.left, i.top, i.right, i.bottom);
            } else {
                int left = insets.getSystemWindowInsetLeft();
                int top = insets.getSystemWindowInsetTop();
                int right = insets.getSystemWindowInsetRight();
                int bottom = insets.getSystemWindowInsetBottom();
                // Rotated notches can affect the left/right edges on API28/29.
                if (Build.VERSION.SDK_INT >= 28 && insets.getDisplayCutout() != null) {
                    android.view.DisplayCutout cutout = insets.getDisplayCutout();
                    left = Math.max(left, cutout.getSafeInsetLeft());
                    top = Math.max(top, cutout.getSafeInsetTop());
                    right = Math.max(right, cutout.getSafeInsetRight());
                    bottom = Math.max(bottom, cutout.getSafeInsetBottom());
                }
                v.setPadding(left, top, right, bottom);
            }
            return insets;
        });
        content = new FrameLayout(this);
        content.setBackgroundColor(color(R.color.cw_bg));
        root.addView(content, new FrameLayout.LayoutParams(-1, -1));

        // Scrollable native screens remain reachable even with a short
        // landscape viewport, prominent system bars or enlarged text.
        loadingOverlay = new ScrollView(this);
        loadingOverlay.setFillViewport(true);
        loadingOverlay.setBackgroundColor(color(R.color.cw_bg));
        loadingOverlay.setClickable(true);
        loadingContent = new LinearLayout(this);
        loadingContent.setOrientation(LinearLayout.VERTICAL);
        loadingContent.setGravity(Gravity.CENTER);
        loadingOverlay.addView(loadingContent, new ScrollView.LayoutParams(-1, -2));
        spinner = new ProgressBar(this);
        spinner.setIndeterminateTintList(ColorStateList.valueOf(color(R.color.cw_accent)));
        loadingContent.addView(spinner, new LinearLayout.LayoutParams(dp(40), dp(40)));
        loadingText = text(R.string.loading, 14, color(R.color.cw_muted));
        LinearLayout.LayoutParams loadingParams = new LinearLayout.LayoutParams(-1, -2);
        loadingParams.topMargin = dp(18);
        loadingContent.addView(loadingText, loadingParams);
        root.addView(loadingOverlay, new FrameLayout.LayoutParams(-1, -1));

        errorOverlay = new ScrollView(this);
        errorOverlay.setFillViewport(true);
        errorOverlay.setBackgroundColor(color(R.color.cw_bg));
        errorOverlay.setClickable(true);
        errorOverlay.setVisibility(View.GONE);
        errorContent = new LinearLayout(this);
        errorContent.setOrientation(LinearLayout.VERTICAL);
        errorContent.setGravity(Gravity.CENTER);
        errorOverlay.addView(errorContent, new ScrollView.LayoutParams(-1, -2));
        errorCard = new LinearLayout(this) {
            @Override protected void onMeasure(int widthSpec, int heightSpec) {
                // On a wide display cap the card width, but never exceed the
                // measured safe width (after cutouts/insets/padding).
                int maxWidth = Math.min(MeasureSpec.getSize(widthSpec), dp(560));
                super.onMeasure(MeasureSpec.makeMeasureSpec(maxWidth, MeasureSpec.EXACTLY), heightSpec);
            }
        };
        errorCard.setOrientation(LinearLayout.VERTICAL);
        errorCard.setGravity(Gravity.CENTER_HORIZONTAL);
        errorCard.setBackground(background(color(R.color.cw_card), 16, 0xFF344861));
        errorTitle = text(R.string.network_title, 20, color(R.color.cw_text));
        errorTitle.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        errorCard.addView(errorTitle, new LinearLayout.LayoutParams(-1, -2));
        errorBody = text(R.string.network_debug, 14, color(R.color.cw_muted));
        LinearLayout.LayoutParams bodyParams = new LinearLayout.LayoutParams(-1, -2);
        bodyParams.topMargin = dp(12);
        bodyParams.bottomMargin = dp(18);
        errorCard.addView(errorBody, bodyParams);
        retry = new Button(this);
        retry.setText(R.string.retry);
        retry.setAllCaps(false);
        retry.setTextColor(0xFF0D2B2D);
        retry.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        retry.setBackground(background(color(R.color.cw_accent), 10, 0));
        retry.setOnClickListener(v -> loadGame());
        errorCard.addView(retry, new LinearLayout.LayoutParams(-1, dp(48)));
        Button close = new Button(this);
        close.setText(R.string.close_app);
        close.setAllCaps(false);
        close.setTextColor(color(R.color.cw_text));
        close.setBackground(background(color(R.color.cw_bg), 10, 0xFF344861));
        close.setOnClickListener(v -> finish());
        LinearLayout.LayoutParams closeParams = new LinearLayout.LayoutParams(-1, dp(48));
        closeParams.topMargin = dp(8);
        errorCard.addView(close, closeParams);
        LinearLayout.LayoutParams cardParams = new LinearLayout.LayoutParams(-1, -2);
        cardParams.gravity = Gravity.CENTER_HORIZONTAL;
        errorContent.addView(errorCard, cardParams);
        root.addView(errorOverlay, new FrameLayout.LayoutParams(-1, -1));
        updateNativeMetrics(getResources().getConfiguration());
        setContentView(root);
        root.requestApplyInsets();
    }

    private void updateNativeMetrics(Configuration config) {
        if (loadingContent == null || errorContent == null || errorCard == null) return;
        boolean shortViewport = config.orientation == Configuration.ORIENTATION_LANDSCAPE ||
                (config.screenHeightDp > 0 && config.screenHeightDp < 400);
        int outer = dp(shortViewport ? 10 : 22);
        int inner = dp(shortViewport ? 14 : 20);
        loadingContent.setPadding(outer, outer, outer, outer);
        errorContent.setPadding(outer, outer, outer, outer);
        errorCard.setPadding(inner, inner, inner, inner);
        errorTitle.setTextSize(shortViewport ? 18 : 20);
        LinearLayout.LayoutParams spinnerParams = (LinearLayout.LayoutParams) spinner.getLayoutParams();
        spinnerParams.width = dp(shortViewport ? 30 : 40);
        spinnerParams.height = spinnerParams.width;
        spinner.setLayoutParams(spinnerParams);
        LinearLayout.LayoutParams loadingParams = (LinearLayout.LayoutParams) loadingText.getLayoutParams();
        loadingParams.topMargin = dp(shortViewport ? 10 : 18);
        loadingText.setLayoutParams(loadingParams);
        LinearLayout.LayoutParams errorParams = (LinearLayout.LayoutParams) errorBody.getLayoutParams();
        errorParams.topMargin = dp(shortViewport ? 8 : 12);
        errorParams.bottomMargin = dp(shortViewport ? 10 : 18);
        errorBody.setLayoutParams(errorParams);
    }

    @Override
    public void onConfigurationChanged(Configuration newConfig) {
        super.onConfigurationChanged(newConfig);
        // Orientation/screen size are handled in the existing Activity.
        // Preserve the exact same WebView/document and sessionStorage: never
        // reload, replace, or restore a fresh game during ordinary rotation.
        if (root != null) {
            updateNativeMetrics(newConfig);
            root.requestLayout();
            root.requestApplyInsets();
            if (webView != null) {
                webView.requestLayout();
                webView.invalidate();
            }
            // Rotation may deliver the final cutout/IME inset one layout later.
            root.post(() -> {
                if (!destroyed && root != null) root.requestApplyInsets();
            });
        }
    }

    private static WebResourceResponse blockedResponse() {
        return new WebResourceResponse("text/plain", "UTF-8", 403, "Forbidden",
                Collections.singletonMap("Cache-Control", "no-store"),
                new ByteArrayInputStream("Blocked origin".getBytes(StandardCharsets.UTF_8)));
    }

    private void disableServiceWorkerNetwork() {
        ServiceWorkerController sw = ServiceWorkerController.getInstance();
        ServiceWorkerWebSettings settings = sw.getServiceWorkerWebSettings();
        // Actual game uses a foreground web view; no service-worker networking.
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setBlockNetworkLoads(true);
        sw.setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest request) {
                return blockedResponse();
            }
        });
    }

    @SuppressLint("SetJavaScriptEnabled")
    @SuppressWarnings("deprecation")
    private void createWebView() {
        webView = new WebView(this);
        webView.setBackgroundColor(color(R.color.cw_bg));
        webView.setOverScrollMode(View.OVER_SCROLL_NEVER);
        WebSettings settings = webView.getSettings();
        // The actual React/MapLibre game requires JS & session DOM storage; only
        // this explicitly owned origin is accepted. No native JavaScript bridge.
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setDatabaseEnabled(false);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setAllowFileAccessFromFileURLs(false);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setGeolocationEnabled(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setSupportMultipleWindows(false);
        settings.setMediaPlaybackRequiresUserGesture(true);
        settings.setSaveFormData(false);
        settings.setSafeBrowsingEnabled(true);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setUserAgentString(settings.getUserAgentString() + " " + ANDROID_MARKER);
        CookieManager.getInstance().setAcceptThirdPartyCookies(webView, false);
        webView.setWebViewClient(Build.VERSION.SDK_INT >= 27 ? new GameClient27() : new GameClient());
        webView.setWebChromeClient(new WebChromeClient() {
            @Override public void onPermissionRequest(PermissionRequest request) {
                request.deny();
            }
            @Override public void onGeolocationPermissionsShowPrompt(String requestingOrigin,
                    GeolocationPermissions.Callback callback) {
                callback.invoke(requestingOrigin, false, false);
            }
            @Override public boolean onShowFileChooser(WebView view, ValueCallback<android.net.Uri[]> cb,
                    FileChooserParams params) {
                cb.onReceiveValue(null);
                return true;
            }
        });
        content.addView(webView, new FrameLayout.LayoutParams(-1, -1));
    }

    private int networkBody() {
        return BuildConfig.DEBUG ? R.string.network_debug : R.string.network_release;
    }

    private void loadGame() {
        if (destroyed || origin == null) return;
        if (webView == null) createWebView();
        mainFailed = false;
        errorOverlay.setVisibility(View.GONE);
        loadingOverlay.setVisibility(View.VISIBLE);
        handler.removeCallbacks(loadTimeout);
        handler.postDelayed(loadTimeout, LOAD_TIMEOUT_MS);
        webView.loadUrl(origin.launchUrl());
    }

    private void showError(int titleId, int bodyId, boolean canRetry) {
        if (destroyed || loadingOverlay == null) return;
        mainFailed = true;
        handler.removeCallbacks(loadTimeout);
        loadingOverlay.setVisibility(View.GONE);
        errorTitle.setText(titleId);
        errorBody.setText(bodyId);
        retry.setVisibility(canRetry ? View.VISIBLE : View.GONE);
        errorOverlay.setVisibility(View.VISIBLE);
    }

    private void blockNavigation(WebView view, boolean mainFrame) {
        if (mainFrame) {
            view.stopLoading();
            showError(R.string.blocked_title, R.string.blocked_body, true);
        }
    }

    private class GameClient extends WebViewClient {
        @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest r) {
            if (origin != null && origin.allows(r.getUrl().toString())) return false;
            blockNavigation(view, r.isForMainFrame());
            return true;
        }

        @Override @SuppressWarnings("deprecation")
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            if (origin != null && origin.allows(url)) return false;
            blockNavigation(view, true);
            return true;
        }

        @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest r) {
            return origin != null && origin.allows(r.getUrl().toString()) ? null : blockedResponse();
        }

        @Override public void onPageStarted(WebView view, String url, android.graphics.Bitmap icon) {
            if (origin == null || !origin.allows(url)) blockNavigation(view, true);
        }

        @Override public void onPageFinished(WebView view, String url) {
            if (!mainFailed && origin != null && origin.allows(url)) {
                handler.removeCallbacks(loadTimeout);
                loadingOverlay.setVisibility(View.GONE);
                errorOverlay.setVisibility(View.GONE);
            }
        }

        @Override public void onReceivedError(WebView view, WebResourceRequest r, WebResourceError e) {
            if (r.isForMainFrame()) showError(R.string.network_title, networkBody(), true);
        }

        @Override public void onReceivedHttpError(WebView view, WebResourceRequest r, WebResourceResponse e) {
            if (r.isForMainFrame()) showError(R.string.network_title, networkBody(), true);
        }

        @Override public void onReceivedSslError(WebView view, SslErrorHandler ssl, SslError error) {
            // Never use proceed() or user override, including debug builds.
            ssl.cancel();
            view.stopLoading();
            showError(R.string.tls_title, R.string.tls_body, true);
        }

        @Override public boolean onRenderProcessGone(WebView view, RenderProcessGoneDetail detail) {
            if (view == webView) {
                content.removeView(view);
                view.destroy();
                webView = null;
                showError(R.string.renderer_title, R.string.renderer_body, true);
            }
            return true;
        }
    }

    // Isolate API-specific callback types so API26 need not resolve them.
    @TargetApi(27)
    private final class GameClient27 extends GameClient {
        @Override public void onSafeBrowsingHit(WebView view, WebResourceRequest request,
                                                 int threatType, SafeBrowsingResponse response) {
            response.backToSafety(true);
            showError(R.string.blocked_title, R.string.blocked_body, true);
        }
    }

    @TargetApi(33)
    private static final class BackApi33 {
        static Object register(Activity activity, Runnable action) {
            OnBackInvokedCallback cb = action::run;
            activity.getOnBackInvokedDispatcher().registerOnBackInvokedCallback(
                    OnBackInvokedDispatcher.PRIORITY_DEFAULT, cb);
            return cb;
        }
        static void unregister(Activity activity, Object callback) {
            activity.getOnBackInvokedDispatcher().unregisterOnBackInvokedCallback(
                    (OnBackInvokedCallback) callback);
        }
    }

    private void handleBack() {
        if (errorOverlay != null && errorOverlay.getVisibility() == View.VISIBLE) {
            finish();
        } else if (webView != null && webView.canGoBack()) {
            webView.goBack();
        } else {
            finish();
        }
    }

    @Override @SuppressWarnings("deprecation")
    public void onBackPressed() { handleBack(); }

    @Override protected void onPause() {
        if (webView != null) {
            webView.onPause();
            webView.pauseTimers();
        }
        super.onPause();
    }

    @Override protected void onResume() {
        super.onResume();
        if (webView != null) {
            webView.resumeTimers();
            webView.onResume();
        }
    }

    @Override protected void onDestroy() {
        destroyed = true;
        handler.removeCallbacks(loadTimeout);
        if (Build.VERSION.SDK_INT >= 33 && backCallback != null) {
            BackApi33.unregister(this, backCallback);
        }
        if (webView != null) {
            webView.stopLoading();
            ViewGroup parent = (ViewGroup) webView.getParent();
            if (parent != null) parent.removeView(webView);
            webView.destroy();
            webView = null;
        }
        super.onDestroy();
    }
}
