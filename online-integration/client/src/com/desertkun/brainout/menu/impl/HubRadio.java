package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.Gdx;
import com.desertkun.brainout.BrainOutClient;
import org.json.JSONArray;
import org.json.JSONObject;
import java.io.*;
import java.net.*;
import java.util.*;
import java.util.concurrent.*;

/** Hub state stays on the render thread; diskless PCM playback runs in its own worker. */
public final class HubRadio {
    private static final ExecutorService worker = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "hub-radio-media"); t.setDaemon(true); return t;
    });
    private static final ExecutorService controls = Executors.newSingleThreadExecutor(r -> {
        Thread t = new Thread(r, "hub-radio-control"); t.setDaemon(true); return t;
    });
    public static JSONObject state = new JSONObject();
    public static String status = "Очередь пуста";
    public static boolean adding;
    private static boolean active;
    private static boolean syncHost=true, personalPolling;
    private static long personalPollAt, sharedReceived;
    private static JSONObject sharedState;
    private static double sharedTravel;
    public static boolean isSynchronized(){return syncHost;}
    public static boolean canControl(){return !syncHost || HomeHub.OWNER;}
    public static void setSynchronized(boolean value){
        if(HomeHub.OWNER)value=true;
        if(syncHost==value)return;
        syncHost=value;session++;stop();adding=false;personalPolling=false;personalPollAt=0;
        revision=-1;desired="";receivedAt=0;state=new JSONObject();failed.clear();
        guitarFallback=false;retryAt=0;paused=true;
        status=value?"Подключение к эфиру хозяина…":"Личный плейлист…";
        if(Gdx.app!=null && !HomeHub.OWNER)Gdx.app.getPreferences("hub-radio").putBoolean("sync-host",value).flush();
        if(value && sharedState!=null && System.nanoTime()-sharedReceived<12_000_000_000L)
            acceptPlayback(sharedState,sharedTravel+(sharedState.optBoolean("paused",true)?0:(System.nanoTime()-sharedReceived)/1e9));
    }
    private static void pollPersonal(){
        if(syncHost || personalPolling || HomeHub.ENDPOINT==null || System.nanoTime()<personalPollAt)return;
        personalPolling=true;personalPollAt=System.nanoTime()+900_000_000L;
        int generation=session;String credential=HomeHub.token();
        controls.execute(()->{
            if(generation!=session)return;
            try {
                long sent=System.nanoTime();JSONObject value=HomeHub.request("radio-personal",null,credential);
                double travel=(System.nanoTime()-sent)/2e9;
                Gdx.app.postRunnable(()->{if(generation==session){personalPolling=false;acceptPlayback(value,travel);}});
            } catch(Exception ex){Gdx.app.postRunnable(()->{if(generation==session){personalPolling=false;status=ex.getMessage();}});}
        });
    }
    private static int revision = -1;
    private static volatile int session;
    private static volatile long receivedAt;
    private static volatile double anchor;
    private static double snapshotTravel;
    private static volatile boolean paused = true;
    private static RadioStream music;
    private static int corrections;
    private static String playing = "", desired = "";
    private static final Set<String> failed = new HashSet<>();
    private static boolean guitarFallback;
    private static long retryAt;
    private static final long RETRY_DELAY_NANOS = 30_000_000_000L;

    // Keep the guitar through connection attempts; only audible playback replaces it.
    private static void updateRecovery(boolean audible, long now) {
        if (audible) { guitarFallback=false; retryAt=0; }
        else if (guitarFallback && retryAt!=0 && now>=retryAt) {
            failed.clear(); retryAt=0;
        }
    }
    private static void exhausted(long now) {
        guitarFallback=true;
        if(retryAt==0)retryAt=now+RETRY_DELAY_NANOS;
    }

    public static void enter() {
        active=true;
        if(Gdx.app!=null)setSynchronized(Gdx.app.getPreferences("hub-radio").getBoolean("sync-host",true));
        HubRadioSpatial.update();
    }
    public static boolean isActive(){return active;}
    public static void leave() {
        active = false; session++; revision = -1; sharedState=null;personalPolling=false;personalPollAt=0; guitarFallback=false; retryAt=0;
        state = new JSONObject(); desired = ""; receivedAt=0; failed.clear(); stop();
        if(BrainOutClient.MusicMng!=null){BrainOutClient.MusicMng.setHubSpatial(1,0);BrainOutClient.MusicMng.resetRadioOverride();}
    }
    private static void stop() {
        if (music != null) { music.dispose(); music = null; }

        playing = "";
    }
    public static boolean replacesBackground() {
        return active && !guitarFallback && !state.optBoolean("paused",true) && state.optJSONArray("queue") != null && state.getJSONArray("queue").length() > 0;
    }
    public static void accept(JSONObject value, double travelSeconds) {
        if(!active || value==null)return;
        sharedState=value;sharedTravel=travelSeconds;sharedReceived=System.nanoTime();
        if(HomeHub.OWNER && !syncHost)setSynchronized(true);
        else if(syncHost)acceptPlayback(value,travelSeconds);
    }
    private static void acceptPlayback(JSONObject value, double travelSeconds) {
        if (!active || value == null) return;
        float previous=position();
        boolean wasPaused=paused;
        state=value;
        snapshotTravel=travelSeconds;
        paused=value.optBoolean("paused",true);
        anchor=value.optDouble("position",0)+(paused?0:travelSeconds);
        receivedAt=System.nanoTime();
        int next=value.optInt("revision");
        String current=value.optString("current");
        if(revision!=next || !desired.equals(current)) {
            boolean discontinuity=wasPaused!=paused || Math.abs(previous-anchor)>.45;
            revision=next;desired=current;failed.clear();corrections=0;
            if(!playing.equals(current) || discontinuity)stop();
        }
    }
    public static float requestSecondsLeft(JSONObject request) {
        double age=receivedAt==0?0:(System.nanoTime()-receivedAt)/1e9;
        return (float)Math.max(0,request.optDouble("expires_in",0)-age-snapshotTravel);
    }
    public static float position() {
        return (float)(anchor+(paused || receivedAt==0?0:(System.nanoTime()-receivedAt)/1e9));
    }
    public static void tick() {
        if(!active)return;
        if(HomeHub.OWNER && !syncHost)setSynchronized(true);
        pollPersonal();
        updateRecovery(music!=null && music.isPlaying(),System.nanoTime());
        HubRadioSpatial.update();
        BrainOutClient.MusicMng.setHubSpatial(HubRadioSpatial.gain(),HubRadioSpatial.pan());
        BrainOutClient.MusicMng.setRadioOverride(replacesBackground());
        if(receivedAt!=0 && (System.nanoTime()-receivedAt)/1e9>12) {
            stop();status="Нет связи с радио хаба";return;
        }
        if(desired.isEmpty()) { stop();status="Очередь пуста";return; }
        if(paused) { stop();status="Пауза";return; }
        if(music!=null) {
            music.setSpatial(BrainOutClient.ClientSett.getRadioVolume().getFloatValue()*HubRadioSpatial.gain(),HubRadioSpatial.pan());
            JSONObject track=find(playing);
            if(music.isDone()) {
                if(playing.equals(desired) && track!=null && position()>=track.optDouble("duration")-.5)
                    return; // Wait for the authoritative next-track snapshot.
                failed.add(playing);stop();status="Поток недоступен, ищем замену";
            } else if(music.isPlaying()) {
                status=(playing.equals(desired)?"Играет: ":"Временная замена: ")+(track==null?"":track.optString("title"));
                if(playing.equals(desired) && music.age()>1 && Math.abs(music.getPosition()-position())>.3) {
                    if(++corrections>=3)failed.add(playing);
                    stop();status="Синхронизация потока…";
                }
            }
        }
        if(music==null) {
            JSONObject track=failed.contains(desired)?null:find(desired);
            if(track!=null && position()>=track.optDouble("duration")-.05)return;
            if(track==null) {
                JSONArray tracks=state.optJSONArray("queue");
                if(tracks!=null)for(int i=0;i<tracks.length();i++) {
                    JSONObject t=tracks.getJSONObject(i);
                    if(!failed.contains(t.getString("id"))) { track=t;break; }
                }
            }
            if(track!=null)load(track);
            else {
                exhausted(System.nanoTime());
                status="Треки недоступны — играет гитара. Повторяем подключение…";
            }
        }
    }
    private static JSONObject find(String id) {
        JSONArray tracks = state.optJSONArray("queue");
        if (tracks != null) for (int i=0; i<tracks.length(); i++)
            if (id.equals(tracks.getJSONObject(i).optString("id"))) return tracks.getJSONObject(i);
        return null;
    }
    private static void load(JSONObject track) {
        playing=track.getString("id");
        boolean shared=playing.equals(desired);
        status="Подключение к потоку: "+track.optString("title");
        music=new RadioStream(track.getString("video"),HomeHub.token(),shared?position():0,
                shared?HubRadio::position:null);
        music.setSpatial(BrainOutClient.ClientSett.getRadioVolume().getFloatValue()*HubRadioSpatial.gain(),HubRadioSpatial.pan());
    }
    public static void command(JSONObject body) {
        if(!active || HomeHub.ENDPOINT==null)return;
        int generation=session;
        String credential=HomeHub.token();
        final String action=syncHost?"radio":"radio-personal";
        controls.execute(() -> {
            if(generation!=session)return;
            try {
                long sent=System.nanoTime();JSONObject value=HomeHub.request(action,body,credential);
                double travel=(System.nanoTime()-sent)/2e9;
                if(action.equals("radio-personal"))Gdx.app.postRunnable(()->{if(generation==session)acceptPlayback(value,travel);});
            }
            catch(Exception ex) { Gdx.app.postRunnable(() -> {
                if(generation==session)status=ex.getMessage();
            }); }
        });
    }
    public static void add(String url) {
        if (adding || HomeHub.ENDPOINT == null) return;
        adding=true; status="Проверка ссылки…";
        String credential=HomeHub.token();
        int generation=session;
        worker.execute(() -> {
            try {
                JSONObject track=HomeHub.request("radio-resolve",new JSONObject().put("url",url),credential);
                Gdx.app.postRunnable(() -> {
                    if(generation!=session || !active)return;
                    adding=false;
                    track.put("op","add"); command(track); status=canControl()?"Трек подготовлен":"Заявка отправлена хозяину (3 минуты)";
                });
            } catch(Exception ex) { Gdx.app.postRunnable(() -> {
                if(generation==session){adding=false;status=ex.getMessage();}
            }); }
        });
    }
}
