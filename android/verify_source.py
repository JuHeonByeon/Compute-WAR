"""Static source-level security/variant checks. Does not claim device QA."""
from pathlib import Path
import xml.etree.ElementTree as ET
root=Path(__file__).resolve().parent
main=root/'app/src/main'
A='{http://schemas.android.com/apk/res/android}'
manifest=ET.parse(main/'AndroidManifest.xml').getroot()
assert [p.get(A+'name') for p in manifest.findall('uses-permission')]==['android.permission.INTERNET']
app=manifest.find('application')
assert app.get(A+'allowBackup')=='false'
assert app.get(A+'usesCleartextTraffic')=='false'
assert app.get(A+'networkSecurityConfig')=='@xml/network_security_config'
assert not any(app.findall(tag) for tag in ['service','provider','receiver'])
activity=app.find('activity')
assert activity.get(A+'name')=='.MainActivity'
assert activity.get(A+'exported')=='true'
intent=activity.find('intent-filter')
assert [p.get(A+'name') for p in intent.findall('action')]==['android.intent.action.MAIN']
assert [p.get(A+'name') for p in intent.findall('category')]==['android.intent.category.LAUNCHER']
assert not intent.findall('data')
base=ET.parse(main/'res/xml/network_security_config.xml').getroot()
dbg=ET.parse(root/'app/src/debug/res/xml/network_security_config.xml').getroot()
assert base.find('base-config').get('cleartextTrafficPermitted')=='false'
assert not base.findall('domain-config')
assert dbg.find('base-config').get('cleartextTrafficPermitted')=='false'
domains=dbg.findall('domain-config')
assert len(domains)==1 and domains[0].get('cleartextTrafficPermitted')=='true'
assert len(domains[0].findall('domain'))==1
assert domains[0].find('domain').text=='127.0.0.1'
assert domains[0].find('domain').get('includeSubdomains')=='false'
java=(main/'java/kr/rockmed/computewar/MainActivity.java').read_text()
assert 'addJavascriptInterface(' not in java
assert 'setAllowFileAccess(false)' in java
assert 'setAllowContentAccess(false)' in java
assert 'setAllowFileAccessFromFileURLs(false)' in java
assert 'setAllowUniversalAccessFromFileURLs(false)' in java
assert 'MIXED_CONTENT_NEVER_ALLOW' in java
assert 'setGeolocationEnabled(false)' in java
assert 'ssl.cancel()' in java
assert 'ssl.proceed()' not in java
assert 'setWebContentsDebuggingEnabled(false)' in java
assert 'ComputeWarAndroid/4.0' in java
assert 'setBlockNetworkLoads(true)' in java
assert 'setSafeBrowsingEnabled(true)' in java
gradle=(root/'app/build.gradle').read_text()
for word in ['applicationId \'kr.rockmed.computewar\'','applicationIdSuffix \'.debug\'','compileSdk 36','targetSdk 36','minSdk 26','gameHttpsOrigin','variantBuilder.enable = false','debuggable false']:
    assert word in gradle, word
assert 'signingConfigs' not in gradle
assert activity.get(A+'screenOrientation')=='fullUser'
assert {'orientation','screenSize','screenLayout','smallestScreenSize'} <= set(activity.get(A+'configChanges').split('|'))
rotation=java.split('public void onConfigurationChanged(Configuration newConfig) {',1)[1].split('private static WebResourceResponse',1)[0]
assert 'super.onConfigurationChanged(newConfig)' in rotation
assert 'root.requestApplyInsets()' in rotation and 'webView.requestLayout()' in rotation
for forbidden in ['loadUrl(', 'reload(', 'createWebView(', 'destroy()', 'loadGame(', 'setContentView(']:
    assert forbidden not in rotation, forbidden
assert 'loadingOverlay = new ScrollView(this);' in java
assert 'errorOverlay = new ScrollView(this);' in java
assert java.count('setFillViewport(true)')>=2
assert 'getSafeInsetLeft()' in java and 'getSafeInsetRight()' in java
assert 'versionCode 40002' in gradle and "versionName '4.0.1'" in gradle
print('PASS source static manifest, scoped network config, WebView, origin markers, variant and rotation guards')
