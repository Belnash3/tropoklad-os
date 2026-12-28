package os.tropoklad.link;

import android.Manifest;
import android.app.*;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.*;
import android.text.InputType;
import android.view.*;
import android.webkit.*;
import android.widget.*;
import java.util.concurrent.*;
import java.io.ByteArrayInputStream;

public class LinkActivity extends Activity {
    private static final int MINT=0xff79f6bf, INK=0xff071b15, PAPER=0xffebfff4, MUTED=0xffaac9ba;
    private static final int ASK_MIC=42;
    private final ExecutorService work=Executors.newSingleThreadExecutor();
    private WebView web;
    private Relay relay;
    private WebChromeClient.CustomViewCallback customDone;
    private View custom;
    private FrameLayout stage;
    private PermissionRequest pending;
    private TextView message;
    private Button start;
    private EditText server;
    private int dp(int value){return Math.round(value*getResources().getDisplayMetrics().density);}
    private GradientDrawable shape(int color,int edge,int r){
        GradientDrawable g=new GradientDrawable();g.setColor(color);g.setStroke(dp(1),edge);g.setCornerRadius(dp(r));return g;
    }
    private TextView text(String value,int sp,int color,boolean bold){
        TextView v=new TextView(this);
        v.setText(value);v.setTextSize(sp);v.setTextColor(color);v.setLineSpacing(dp(2),1);
        if(bold)v.setTypeface(Typeface.DEFAULT_BOLD);
        return v;
    }
    private void row(LinearLayout parent,View view,int margin){
        LinearLayout.LayoutParams lp=new LinearLayout.LayoutParams(-1,-2);lp.topMargin=dp(margin);parent.addView(view,lp);
    }
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        getWindow().setStatusBarColor(INK);getWindow().setNavigationBarColor(INK);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        launcher();
    }
    private void launcher(){
        ScrollView root=new ScrollView(this);
        root.setFillViewport(true);
        root.setBackground(new GradientDrawable(GradientDrawable.Orientation.TL_BR,new int[]{0xff144131,INK,0xff05140f}));
        LinearLayout body=new LinearLayout(this);
        body.setPadding(dp(24),dp(40),dp(24),dp(30));body.setOrientation(LinearLayout.VERTICAL);body.setGravity(Gravity.CENTER_VERTICAL);
        root.addView(body,new ScrollView.LayoutParams(-1,-2));
        row(body,text("Т Р О П О К Л А Д     /     PC",12,MINT,true),0);
        row(body,text("Tropo Link",36,PAPER,true),12);
        row(body,text("Рабочий стол и звук вашего компьютера по локальной сети.",16,MUTED,false),9);
        LinearLayout card=new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(shape(0xff0b251d,0xff295445,18));card.setPadding(dp(18),dp(20),dp(18),dp(20));
        row(body,card,30);
        row(card,text("Адрес сервера",14,PAPER,true),0);
        server=new EditText(this);
        server.setSingleLine(true);server.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_URI);
        server.setHint("192.168.1.30:8443");server.setHintTextColor(0xff72988a);server.setTextColor(PAPER);
        server.setText(getPreferences(0).getString("last","tropoklad.local"));
        server.setSelectAllOnFocus(true);server.setPadding(dp(12),dp(12),dp(12),dp(12));
        server.setBackground(shape(0xff061711,0xff35745d,10));
        row(card,server,10);
        start=new Button(this);start.setText("Подключиться   →");start.setAllCaps(false);start.setTextSize(16);
        start.setTextColor(INK);start.setTypeface(Typeface.DEFAULT_BOLD);start.setBackground(shape(MINT,MINT,10));
        start.setOnClickListener(v->lookup());row(card,start,16);
        message=text("Адрес и отпечаток доступны на сервере в меню Tropo Link.",13,MUTED,false);
        row(card,message,16);
        row(body,text("Микрофон подключается только по вашему запросу.",13,MUTED,false),20);
        server.setOnEditorActionListener((v,a,event)->{if(start.isEnabled())lookup();return true;});
        setContentView(root);
    }
    private void lookup(){
        String target=server.getText().toString();
        start.setEnabled(false);message.setText("Проверяю адрес и сертификат…");
        work.execute(()->{
            try{Relay.Peer peer=Relay.inspect(target);runOnUiThread(()->trust(peer));}
            catch(Exception e){runOnUiThread(()->{
                message.setText("Нет соединения. Проверьте адрес, время и подключение к одной сети Wi-Fi.");
                start.setEnabled(true);
            });}
        });
    }
    private void trust(Relay.Peer peer){
        if(isFinishing()||isDestroyed())return;
        start.setEnabled(true);message.setText("");
        String pinned=getPreferences(0).getString("pin:"+peer.name,"");
        if(peer.fingerprint.equals(pinned)){connect(peer);return;}
        new AlertDialog.Builder(this).setTitle(pinned.isEmpty()?"Проверьте сервер":"Сертификат изменился")
          .setMessage(peer.name+"\n\nСверьте SHA-256 по доверенному каналу с отпечатком из команды tropo-web на сервере.\n\n"+peer.fingerprint)
          .setNegativeButton("Отмена",null).setPositiveButton("Совпадает",(d,w)->{
              getPreferences(0).edit().putString("pin:"+peer.name,peer.fingerprint).apply();connect(peer);
          }).show();
    }
    private void connect(Relay.Peer peer){
        if(web!=null)return;
        try{relay=new Relay(peer,p->getAssets().open("web/"+p));}
        catch(Exception ex){message.setText("Не удалось открыть сеанс.");return;}
        getPreferences(0).edit().putString("last",peer.name).apply();
        web=new WebView(this);web.setBackgroundColor(INK);
        stage=new FrameLayout(this);stage.setBackgroundColor(INK);
        stage.addView(web,new FrameLayout.LayoutParams(-1,-1));
        WebSettings settings=web.getSettings();
        settings.setJavaScriptEnabled(true);settings.setDomStorageEnabled(false);settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);settings.setSupportMultipleWindows(false);
        settings.setCacheMode(WebSettings.LOAD_NO_CACHE);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView w,WebResourceRequest req){
                if(!internal(req.getUrl()))return true;
                if("/done".equals(req.getUrl().getPath())){w.post(()->exit());return true;}
                return !"/".equals(req.getUrl().getPath());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView w,WebResourceRequest req){
                return internal(req.getUrl())?null:new WebResourceResponse("text/plain","utf-8",new ByteArrayInputStream(new byte[0]));
            }
            @Override public void onPageFinished(WebView w,String url){
                if(relay!=null&&w==web)w.evaluateJavascript("document.getElementById('server').textContent="+org.json.JSONObject.quote(peer.name),null);
            }
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public void onPermissionRequest(PermissionRequest request){
                if(!internal(request.getOrigin())||request.getResources().length!=1||
                   !PermissionRequest.RESOURCE_AUDIO_CAPTURE.equals(request.getResources()[0])||pending!=null){request.deny();return;}
                if(checkSelfPermission(Manifest.permission.RECORD_AUDIO)==PackageManager.PERMISSION_GRANTED)
                    request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
                else{pending=request;requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO},ASK_MIC);}
            }
            @Override public void onPermissionRequestCanceled(PermissionRequest request){if(pending==request)pending=null;}
            @Override public void onShowCustomView(View view,CustomViewCallback callback){
                if(custom!=null){callback.onCustomViewHidden();return;}
                custom=view;customDone=callback;
                stage.addView(custom,new FrameLayout.LayoutParams(-1,-1));
                getWindow().getDecorView().setSystemUiVisibility(5894);
            }
            @Override public void onHideCustomView(){normal();}
        });
        CookieManager cookies=CookieManager.getInstance();
        cookies.setAcceptCookie(true);cookies.setAcceptThirdPartyCookies(web,false);
        setContentView(stage);
        Relay current=relay;
        cookies.setCookie(current.origin()+"/",current.gateCookie(),accepted->{
            if(relay!=current||web==null)return;
            if(accepted)web.loadUrl(current.origin()+"/");else exit();
        });
    }
    private boolean internal(Uri uri){
        return relay!=null&&uri!=null&&"http".equals(uri.getScheme())&&
               ("http://"+uri.getEncodedAuthority()).equals(relay.origin());
    }
    private void normal(){
        if(custom==null)return;
        stage.removeView(custom);custom=null;
        getWindow().getDecorView().setSystemUiVisibility(View.SYSTEM_UI_FLAG_VISIBLE);
        if(customDone!=null){WebChromeClient.CustomViewCallback cb=customDone;customDone=null;cb.onCustomViewHidden();}
    }
    @Override public void onRequestPermissionsResult(int code,String[] names,int[] values){
        super.onRequestPermissionsResult(code,names,values);
        if(code==ASK_MIC&&pending!=null){
            PermissionRequest request=pending;pending=null;
            if(values.length>0&&values[0]==PackageManager.PERMISSION_GRANTED&&internal(request.getOrigin()))
                request.grant(new String[]{PermissionRequest.RESOURCE_AUDIO_CAPTURE});
            else request.deny();
        }
    }
    private void closeLink(){
        normal();
        if(pending!=null){pending.deny();pending=null;}
        if(web!=null){web.stopLoading();stage.removeView(web);web.destroy();web=null;stage=null;}
        if(relay!=null){relay.close();relay=null;}
        CookieManager.getInstance().removeSessionCookies(null);
    }
    private void exit(){closeLink();launcher();}
    @Override public void onBackPressed(){
        if(custom!=null){normal();return;}
        if(web==null){super.onBackPressed();return;}
        new AlertDialog.Builder(this).setTitle("Отключиться от сервера?").setNegativeButton("Остаться",null)
          .setPositiveButton("Выйти",(d,w)->exit()).show();
    }
    @Override protected void onPause(){
        if(web!=null){web.evaluateJavascript("window.dispatchEvent(new Event('tropo-pause'))",null);web.onPause();}
        super.onPause();
    }
    @Override protected void onResume(){super.onResume();if(web!=null)web.onResume();}
    @Override protected void onDestroy(){closeLink();work.shutdownNow();super.onDestroy();}
}

