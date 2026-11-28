#!/usr/bin/env python3
"""Build project generator: run from repository root with Python 3."""
from pathlib import Path
import re
import csv, io, json, math, os, urllib.request, unicodedata
from pathlib import Path
import re

def enrich_ports(html,root):
    # Fetch on build machine only, never at runtime. Offline build accepts local CSVs.
    def get(filename,url):
        p=root/filename
        if p.exists(): return p.read_text(encoding='utf-8-sig')
        if os.environ.get('HDZ_FETCH_PORTS')!='1': return None
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'HDZ Route Converter build/0.9'})
            with urllib.request.urlopen(req,timeout=25) as r: data=r.read(35_000_001)
            if len(data)>35_000_000: raise ValueError('oversize dataset')
            return data.decode('utf-8-sig')
        except Exception as exc: print(f'WARNING: {filename}: {exc}'); return None
    def csvrows(text):
        if not text:return []
        return [{re.sub('[^a-z0-9]','',k.lower()):v.strip() for k,v in row.items() if k and isinstance(v,str)} for row in csv.DictReader(io.StringIO(text))]
    def coord(a,b):
        try:
            a,b=float(a),float(b)
            return (round(a,6),round(b,6)) if math.isfinite(a) and math.isfinite(b) and abs(a)<=90 and abs(b)<=180 else None
        except (ValueError,TypeError):return None
    def code(s):
        s=re.sub(r'\s+','',s).upper(); return s if re.fullmatch('[A-Z]{2}[A-Z0-9]{3}',s) else ''
    def ddm(s):
        m=re.fullmatch(r'(\d{2})(\d{2})([NS])\s+(\d{3})(\d{2})([EW])',s.upper())
        if not m:return None
        a,b,c,d,e,f=m.groups()
        if int(b)>=60 or int(e)>=60:return None
        return coord((int(a)+int(b)/60)*(-1 if c=='S' else 1),(int(d)+int(e)/60)*(-1 if f=='W' else 1))
    wpi=get('UpdatedPub150.csv','https://msi.nga.mil/api/publications/download?type=view&key=16920959/SFH00000/UpdatedPub150.csv')
    loc=get('code-list.csv','https://raw.githubusercontent.com/datasets/un-locode/main/data/code-list.csv')
    result=[]; seen=set(); wcodes=set(); wcount=0; lcount=0
    for r in csvrows(wpi):
        n=r.get('mainportname') or r.get('mainport'); c=code(r.get('unlocode','')); xy=coord(r.get('latitude',r.get('lat')),r.get('longitude',r.get('lon')))
        if not n or not xy:continue
        key=(n,*xy)
        if key in seen:continue
        seen.add(key)
        cc=c[:2] if c else r.get('countrycode',''); h=r.get('harborsize','').lower(); rank=3 if h in ('large','l') else 2 if h in ('medium','m') else 1
        result.append([n,c,cc,*xy,rank,r.get('alternateportname',r.get('alternate','')),'NGA World Port Index']); wcount+=1
        if c:wcodes.add(c)
    for r in csvrows(loc):
        if not r.get('function','').startswith('1') or r.get('change') in ('X','=') or r.get('status')=='XX':continue
        c=code(r.get('country','')+r.get('location','')); n=r.get('name',''); xy=ddm(r.get('coordinates',''))
        if not c or not n or not xy or c in wcodes:continue
        result.append([n,c,c[:2],*xy,1,r.get('namewodiacritics',''),'UNECE UN/LOCODE via datasets/un-locode']); wcodes.add(c); lcount+=1
    print(f'Port DB: NGA WPI {wcount}, additional UN/LOCODE {lcount}')
    if not result:
        if os.environ.get('HDZ_FETCH_PORTS')=='1':print('WARNING: no port data; APK will retain offline CSV import, not a full port DB.')
        return html
    label=f'NGA WPI: {wcount} · UN/LOCODE additional: {lcount} · reference only'
    payload=json.dumps({'rows':result,'label':label},ensure_ascii=True,separators=(',',':')).replace('<','\\u003c')
    return re.sub(r'const PORT_BUNDLE = [^\n]+; // HDZ_PORT_BUNDLE',lambda m:'const PORT_BUNDLE = '+payload+'; // HDZ_PORT_BUNDLE',html,count=1)

root=Path(__file__).resolve().parent
out=root/'android-build'
source=root/'index.html'
html=enrich_ports(source.read_text(encoding='utf-8'),root)
(root/'dist').mkdir(exist_ok=True)
(root/'dist'/'index-full.html').write_text(html,encoding='utf-8')
if 'Universal Route Converter' not in html or 'a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)' not in html:
    raise SystemExit('Unsupported index.html export implementation. Update build_android.py before building.')
assert html.count('a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)') == 1
html=html.replace('a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)', 'if(window.AndroidRoute){try{AndroidRoute.saveRoute(a.download,t)}finally{URL.revokeObjectURL(url)}}else{a.click();setTimeout(()=>URL.revokeObjectURL(url),3000)}')
html=html.replace('try{await navigator.clipboard.writeText(t);', 'try{if(window.AndroidRoute){AndroidRoute.copyText(t)}else{await navigator.clipboard.writeText(t)};')
csp='<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob: https://tiles.maps.eox.at; connect-src \'none\'; frame-src \'none\'; object-src \'none\'; base-uri \'none\'; form-action \'none\'">'
html=re.sub(r'(<meta charset="utf-8">)',lambda m:m.group(0)+csp,html,count=1,flags=re.I)
if csp not in html: raise SystemExit('Missing charset insertion point')
lab=re.search(r'LAB\s*(\d+)',html)
version=int(lab.group(1)) if lab else 8

def put(name, body):
    p=out/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_text(body,encoding='utf-8')
put('app/src/main/assets/index.html',html)
put('settings.gradle', '''pluginManagement { repositories { google(); mavenCentral(); gradlePluginPortal() } }
dependencyResolutionManagement { repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS); repositories { google(); mavenCentral() } }
rootProject.name = 'HoangDepZaiRoute'
include ':app'
''')
put('build.gradle',"plugins { id 'com.android.application' version '8.7.3' apply false }\n")
put('gradle.properties','android.useAndroidX=true\norg.gradle.jvmargs=-Xmx2048m -Dfile.encoding=UTF-8\n')
put('app/build.gradle',f'''plugins {{ id 'com.android.application' }}
android {{
    namespace 'vn.hoangdepzai.route'
    compileSdk 35
    defaultConfig {{
        applicationId 'vn.hoangdepzai.route'
        minSdk 23
        targetSdk 34
        versionCode {version}
        versionName 'LAB{version:02d}-preview'
    }}
    compileOptions {{ sourceCompatibility JavaVersion.VERSION_17; targetCompatibility JavaVersion.VERSION_17 }}
}}
dependencies {{ implementation 'androidx.webkit:webkit:1.12.1' }}
''')
put('app/src/main/AndroidManifest.xml','''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <uses-permission android:name="android.permission.INTERNET"/>
    <application android:label="HDZ Route Converter" android:icon="@drawable/ic_route" android:allowBackup="false" android:usesCleartextTraffic="false" android:theme="@android:style/Theme.Material.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true" android:configChanges="orientation|screenSize|keyboardHidden">
            <intent-filter><action android:name="android.intent.action.MAIN"/><category android:name="android.intent.category.LAUNCHER"/></intent-filter>
        </activity>
    </application>
</manifest>''')
put('app/src/main/res/drawable/ic_route.xml','''<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="48dp" android:height="48dp" android:viewportWidth="48" android:viewportHeight="48">
    <path android:fillColor="#102235" android:pathData="M0,0H48V48H0Z"/>
    <path android:strokeColor="#35D1C2" android:strokeWidth="2" android:fillColor="#00000000" android:pathData="M8,36L18,24L28,29L40,10"/>
    <path android:fillColor="#FFFFFF" android:pathData="M8,32a4,4 0,1 0,0 8a4,4 0,1 0,0 -8M18,20a4,4 0,1 0,0 8a4,4 0,1 0,0 -8M28,25a4,4 0,1 0,0 8a4,4 0,1 0,0 -8M40,6a4,4 0,1 0,0 8a4,4 0,1 0,0 -8"/>
</vector>''')
put('app/src/main/java/vn/hoangdepzai/route/MainActivity.java',r'''package vn.hoangdepzai.route;

import android.app.Activity;
import android.os.Bundle;
import android.content.Intent;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.net.Uri;
import android.webkit.*;
import android.widget.Toast;
import androidx.webkit.WebViewAssetLoader;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Collections;

public class MainActivity extends Activity {
    private static final int PICK=110, SAVE=111;
    private static final String HOME="https://appassets.androidplatform.net/assets/index.html";
    private WebView web;
    private ValueCallback<Uri[]> pendingPick;
    private byte[] pendingSave;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        web=new WebView(this);
        setContentView(web);
        WebSettings s=web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(true); // system-selected document URI for the HTML file input
        s.setAllowFileAccessFromFileURLs(false);
        s.setAllowUniversalAccessFromFileURLs(false);
        s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        s.setSupportMultipleWindows(false);
        s.setJavaScriptCanOpenWindowsAutomatically(false);
        final WebViewAssetLoader loader=new WebViewAssetLoader.Builder()
            .addPathHandler("/assets/",new WebViewAssetLoader.AssetsPathHandler(this)).build();
        web.setWebViewClient(new WebViewClient(){
            @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req){
                Uri u=req.getUrl();
                if (HOME.equals(u.toString())) return loader.shouldInterceptRequest(u);
                if ("https".equals(u.getScheme()) && "tiles.maps.eox.at".equals(u.getHost()) && "GET".equals(req.getMethod())) return null;
                if ("content".equals(u.getScheme())) return null;
                return new WebResourceResponse("text/plain","UTF-8",403,"Blocked",Collections.emptyMap(),new ByteArrayInputStream(new byte[0]));
            }
            @Override public boolean shouldOverrideUrlLoading(WebView view,WebResourceRequest req){
                Uri u=req.getUrl();
                if(HOME.equals(u.toString())) return false;
                if(req.isForMainFrame() && req.hasGesture() && "https".equals(u.getScheme()) &&
                    ("cloudless.eox.at".equals(u.getHost())||"eox.at".equals(u.getHost())||"creativecommons.org".equals(u.getHost()))) {
                    try { startActivity(new Intent(Intent.ACTION_VIEW,u)); } catch(Exception ignored){}
                }
                return true;
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView view,ValueCallback<Uri[]> cb,FileChooserParams params){
                if(pendingPick!=null) pendingPick.onReceiveValue(null);
                pendingPick=cb;
                Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*");
                i.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                try {startActivityForResult(i,PICK);}catch(Exception e){pendingPick=null;cb.onReceiveValue(null);toast("Không mở được trình chọn file");}
                return true;
            }
        });
        web.addJavascriptInterface(new RouteBridge(),"AndroidRoute");
        web.loadUrl(HOME);
    }
    private void toast(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
    private class RouteBridge {
        @JavascriptInterface public void saveRoute(String fileName,String text){
            runOnUiThread(()->{
                if(pendingSave!=null){toast("Đang lưu file khác");return;}
                if(text==null || text.length()>8000000){toast("File quá lớn");return;}
                String name=fileName==null?"route.rtz":fileName.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}]","_");
                if(name.trim().isEmpty()) name="route.rtz";
                pendingSave=text.getBytes(StandardCharsets.UTF_8);
                Intent i=new Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("application/octet-stream");
                i.putExtra(Intent.EXTRA_TITLE,name);
                i.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION);
                try {startActivityForResult(i,SAVE);}catch(Exception e){pendingSave=null;toast("Không mở được nơi lưu file");}
            });
        }
        @JavascriptInterface public void copyText(String text){
            runOnUiThread(()->{ClipboardManager cm=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);if(cm!=null)cm.setPrimaryClip(ClipData.newPlainText("Route coordinates",text));});
        }
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==PICK){
            ValueCallback<Uri[]> cb=pendingPick; pendingPick=null;
            Uri u=result==RESULT_OK && data!=null?data.getData():null;
            if(cb!=null)cb.onReceiveValue(u!=null && "content".equals(u.getScheme())?new Uri[]{u}:null);
        }else if(request==SAVE){
            byte[] bytes=pendingSave;pendingSave=null;
            if(bytes==null || result!=RESULT_OK || data==null || data.getData()==null)return;
            try(OutputStream os=getContentResolver().openOutputStream(data.getData(),"w")){
                if(os==null)throw new IOException("No output stream");
                os.write(bytes);os.flush();
                toast("Đã lưu route");
            }catch(Exception e){toast("Lỗi lưu route: "+e.getMessage());}
        }
    }
    @Override public void onBackPressed(){super.onBackPressed();}
    @Override protected void onDestroy(){if(pendingPick!=null){pendingPick.onReceiveValue(null);pendingPick=null;}if(web!=null){web.removeJavascriptInterface("AndroidRoute");web.destroy();}super.onDestroy();}
}
''')
print(f'Android project created: {out} | LAB{version:02d}')
