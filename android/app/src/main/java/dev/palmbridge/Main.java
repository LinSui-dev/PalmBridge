package dev.palmbridge;

import android.app.Activity;
import android.os.Bundle;
import android.net.ConnectivityManager;
import android.net.Network;
import android.webkit.*;
import java.net.*;
import java.io.*;
import android.util.Base64;
import java.security.KeyStore;
import android.security.keystore.KeyProperties;
import android.security.keystore.KeyGenParameterSpec;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;

public class Main extends Activity {
    private WebView view;
    private ConnectivityManager networks;
    private final ConnectivityManager.NetworkCallback changes = new ConnectivityManager.NetworkCallback() {
        private Network last;
        @Override public void onAvailable(Network network) {
            Network previous = last;
            last = network;
            if (previous != null && !network.equals(previous)) notifyPage();
        }
        @Override public void onLost(Network network) {
            if (network.equals(last)) notifyPage();
        }
        private void notifyPage() {
            runOnUiThread(() -> {
                if (!isDestroyed() && !isFinishing())
                    view.evaluateJavascript("window.networkChanged?.()", null);
            });
        }
    };
    private PermissionRequest camera;
    private static final String HOME = "https://palm.invalid/";

    public void onCreate(Bundle state) {
        super.onCreate(state);
        view = new WebView(this);
        setContentView(view);
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            view.setOnApplyWindowInsetsListener((v, insets) -> {
                android.graphics.Insets pad = insets.getInsets(
                        android.view.WindowInsets.Type.systemBars() |
                        android.view.WindowInsets.Type.displayCutout() |
                        android.view.WindowInsets.Type.ime());
                v.setPadding(pad.left, pad.top, pad.right, pad.bottom);
                return insets;
            });
        }
        WebSettings config = view.getSettings();
        config.setJavaScriptEnabled(true);
        config.setDomStorageEnabled(true);
        config.setAllowFileAccess(false);
        config.setAllowContentAccess(false);
        config.setMediaPlaybackRequiresUserGesture(false);
        view.setWebViewClient(new WebViewClient() {
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) { return true; }
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
                String url = r.getUrl().toString();
                if (url.startsWith(HOME)) {
                    String file = url.substring(HOME.length());
                    try {
                        String mime = file.endsWith(".js") ? "application/javascript" :
                            file.endsWith(".json") ? "application/json" :
                            file.endsWith(".css") ? "text/css" : "text/html";
                        return new WebResourceResponse(mime, "utf-8", getAssets().open(file));
                    } catch (IOException ignored) {}
                }
                if ("https".equals(r.getUrl().getScheme()) && !r.isForMainFrame() &&
                    ("POST".equals(r.getMethod()) || "OPTIONS".equals(r.getMethod()))) return null;
                return new WebResourceResponse("text/plain", "utf-8", null);
            }
        });
        view.setWebChromeClient(new WebChromeClient() {
            public void onPermissionRequest(PermissionRequest r) {
                if (!"palm.invalid".equals(r.getOrigin().getHost()) || !"https".equals(r.getOrigin().getScheme())) { r.deny(); return; }
                camera = r;
                requestPermissions(new String[]{"android.permission.CAMERA"}, 1);
            }
            public void onPermissionRequestCanceled(PermissionRequest r) { camera = null; }
        });
        view.addJavascriptInterface(new Vault(), "Vault");
        view.addJavascriptInterface(new Wake(), "LocalNetwork");
        networks = getSystemService(ConnectivityManager.class);
        networks.registerDefaultNetworkCallback(changes);
        view.loadUrl(HOME+"index.html");
    }

    public void onRequestPermissionsResult(int id, String[] names, int[] results) {
        super.onRequestPermissionsResult(id,names,results);
        if (camera == null) return;
        if (results.length > 0 && results[0] == 0)
            camera.grant(new String[]{PermissionRequest.RESOURCE_VIDEO_CAPTURE});
        else camera.deny();
        camera = null;
    }

    @Override public void onBackPressed() {
        view.evaluateJavascript("window.handleBack?.() || false", result -> {
            if (!"true".equals(result)) moveTaskToBack(true);
        });
    }

    public class Vault {
        private SecretKey key() throws Exception {
            String alias = "PalmBridgeDevices";
            KeyStore store = KeyStore.getInstance("AndroidKeyStore");
            store.load(null);
            if (store.containsAlias(alias)) return (SecretKey)store.getKey(alias,null);
            KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
            gen.init(new KeyGenParameterSpec.Builder(alias,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build());
            return gen.generateKey();
        }
        @JavascriptInterface public synchronized boolean write(String json) {
            try {
                Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.ENCRYPT_MODE,key());
                String sealed=Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP)+"."+
                    Base64.encodeToString(cipher.doFinal(json.getBytes("UTF-8")),Base64.NO_WRAP);
                return getSharedPreferences("vault",MODE_PRIVATE).edit().putString("devices",sealed).commit();
            } catch(Exception ignored) {return false;}
        }
        @JavascriptInterface public synchronized String read() {
            String box=getSharedPreferences("vault",MODE_PRIVATE).getString("devices",null);
            if(box==null)return "{}";
            try {
                int dot=box.indexOf('.');
                Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(box.substring(0,dot),Base64.NO_WRAP)));
                return new String(cipher.doFinal(Base64.decode(box.substring(dot+1),Base64.NO_WRAP)),"UTF-8");
            } catch(Exception ignored) {return null;}
        }
    }

    public class Wake {
        @JavascriptInterface public void landscape(boolean active) {
            runOnUiThread(() -> {
                if (android.os.Build.VERSION.SDK_INT >= 30 && getWindow().getInsetsController()!=null) {
                    android.view.WindowInsetsController bars = getWindow().getInsetsController();
                    bars.setSystemBarsBehavior(android.view.WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                    if(active) bars.hide(android.view.WindowInsets.Type.systemBars());
                    else bars.show(android.view.WindowInsets.Type.navigationBars());
                } else {
                    view.setSystemUiVisibility(active ? 4102 : 4);
                }
                setRequestedOrientation(active
                ? android.content.pm.ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                : android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
            });
        }

        @JavascriptInterface public boolean send(String address) {
            String mac = address.replace(":","").replace("-","");
            if (!mac.matches("[a-fA-F0-9]{12}")) return false;
            try (DatagramSocket socket = new DatagramSocket()) {
                byte[] bytes = new byte[102];
                for (int i=0; i<102; i++) {
                    int pos = i%6*2;
                    bytes[i] = i<6 ? (byte)255 : (byte)Integer.parseInt(mac.substring(pos,pos+2),16);
                }
                socket.setBroadcast(true);
                socket.send(new DatagramPacket(bytes,102,InetAddress.getByName("255.255.255.255"),9));
                return true;
            } catch (Exception e) { return false; }
        }
    }

    protected void onPause() {
        view.evaluateJavascript("window.pauseClient?.()",null);
        super.onPause();
    }
    protected void onDestroy() {
        networks.unregisterNetworkCallback(changes);
        view.destroy();
        super.onDestroy();
    }
}
