import com.badlogic.gdx.*;
import com.badlogic.gdx.backends.lwjgl3.*;
import com.badlogic.gdx.graphics.*;
import com.badlogic.gdx.utils.ScreenUtils;
import com.desertkun.brainout.*;
import com.desertkun.brainout.desktop.*;
import com.desertkun.brainout.client.states.CSGame;
import com.desertkun.brainout.menu.impl.*;
import org.json.JSONObject;
import java.nio.file.*;
import java.nio.file.Files;

/** Local test harness only, never included in the shipped game. */
public class SteamGameSmoke {
    static Path folder = Paths.get(System.getenv("STEAM_GAME_LAB"));
    static String lastCommand = "";
    static boolean done;
    public static void main(String[] args) {
        DesktopEnvironment env = new DesktopEnvironment(args);
        Lwjgl3ApplicationConfiguration cfg = new Lwjgl3ApplicationConfiguration();
        cfg.setWindowedMode(1280, 800); cfg.setInitialVisible(false); cfg.setForegroundFPS(60);
        cfg.setBackBufferConfig(8,8,8,8,16,8,0);
        Thread tick = new Thread(() -> {
            for (int i=0; i<1200 && !done; i++) {
                try { Thread.sleep(250); } catch(Exception ignored) {}
                if(Gdx.app!=null) Gdx.app.postRunnable(SteamGameSmoke::check);
            }
            if(Gdx.app!=null) Gdx.app.exit();
        });
        tick.setDaemon(true); tick.start();
        new Lwjgl3Application(BrainOutDesktop.initDesktopInstance(env,DesktopSettings.GetDesktopSettings(env)),cfg);
    }
    static void write(String name, JSONObject o) throws Exception {
        Path next=folder.resolve(name+".tmp");
        Files.writeString(next,o.toString());
        Files.move(next,folder.resolve(name),StandardCopyOption.REPLACE_EXISTING);
    }
    static void check() {
        if(done || BrainOutClient.ClientController==null)return;
        try {
            CSGame game=BrainOutClient.ClientController.getState() instanceof CSGame ? (CSGame)BrainOutClient.ClientController.getState() : null;
            JSONObject state=new JSONObject().put("ready",game!=null).put("player",game!=null&&game.getPlayerData()!=null)
                .put("lobby",BrainOutClient.ClientController.isLobby()).put("owner",HomeHub.OWNER)
                .put("steam",HomeHub.STEAM).put("tcp",BrainOutClient.ClientController.getServerTcpPort())
                .put("radioTitle",HubRadio.state.optJSONArray("queue") == null || HubRadio.state.optJSONArray("queue").length()==0 ? "" : HubRadio.state.getJSONArray("queue").getJSONObject(0).optString("title"))
                .put("menu",BrainOutClient.getInstance().topState().topMenu()==null ? "" : BrainOutClient.getInstance().topState().topMenu().getClass().getSimpleName());
            write("state.json",state);
            Path file=folder.resolve("command.json");
            if(!Files.exists(file))return;
            JSONObject command=new JSONObject(Files.readString(file));
            String id=command.getString("id");
            if(id.equals(lastCommand))return;
            lastCommand=id;
            String action=command.getString("action");
            switch(action) {
                case "steam-ui": BrainOutClient.getInstance().topState().pushMenu(new SteamHubMenu()); break;
                case "action-fixes": ActionFixChecks.run(game);break;
                case "server-ui": BrainOutClient.getInstance().topState().pushMenu(new ServerLobbyMenu()); break;
                case "server-settings":
                    java.lang.reflect.Method page = ServerLobbyMenu.class.getDeclaredMethod("page", String.class);
                    page.setAccessible(true); page.invoke(BrainOutClient.getInstance().topState().topMenu(), "settings"); break;
                case "server-save":
                    Object lobbyMenu = BrainOutClient.getInstance().topState().topMenu();
                    java.lang.reflect.Field field = ServerLobbyMenu.class.getDeclaredField("name");field.setAccessible(true);
                    ((com.badlogic.gdx.scenes.scene2d.ui.TextField)field.get(lobbyMenu)).setText(command.getString("name"));
                    java.lang.reflect.Method save = ServerLobbyMenu.class.getDeclaredMethod("save");save.setAccessible(true);save.invoke(lobbyMenu);break;
                case "server-ui-check":
                    Object ownerMenu=BrainOutClient.getInstance().topState().topMenu();
                    Object cap=field(ownerMenu,"capacity"),botControl=field(ownerMenu,"bots");
                    invoke(cap,"setValue",new Class[]{int.class},4);invoke(botControl,"setValue",new Class[]{int.class},30);
                    if((Integer)invoke(botControl,"value",new Class[]{})!=3)throw new AssertionError("Bots must reserve a human slot");
                    invoke(cap,"setValue",new Class[]{int.class},2);
                    if((Integer)invoke(botControl,"value",new Class[]{})!=1)throw new AssertionError("Reducing slots must clamp bots");
                    invoke(cap,"setValue",new Class[]{int.class},8);invoke(botControl,"setValue",new Class[]{int.class},2);
                    String explanation=((com.badlogic.gdx.scenes.scene2d.ui.Label)field(ownerMenu,"presetDescription")).getText().toString();
                    if(!explanation.contains("Без основного оружия"))throw new AssertionError("Missing preset explanation: "+explanation);
                    com.badlogic.gdx.scenes.scene2d.ui.Table card=(com.badlogic.gdx.scenes.scene2d.ui.Table)field(ownerMenu,"mapCard");
                    if(!(((com.badlogic.gdx.scenes.scene2d.ui.Image)card.getChildren().first()).getDrawable()!=null))throw new AssertionError("Missing map preview");
                    System.out.println("COMPACT_SETTINGS_COUNTERS_RULES_PREVIEW_PASS");break;
                case "server-maps": invoke(BrainOutClient.getInstance().topState().topMenu(),"chooseMap",new Class[]{});break;
                case "server-preset-preview":
                    Object settingsMenu=BrainOutClient.getInstance().topState().topMenu();
                    java.util.List<String> presetIds=(java.util.List<String>)field(settingsMenu,"presetIds");
                    ((com.badlogic.gdx.scenes.scene2d.ui.SelectBox<?>)field(settingsMenu,"preset")).setSelectedIndex(presetIds.indexOf(command.getString("preset")));break;
                case "browser-sort-check":
                    Object browser=BrainOutClient.getInstance().topState().topMenu();Object original=field(browser,"entries");
                    org.json.JSONArray sample=new org.json.JSONArray();
                    sample.put(new JSONObject().put("code","111").put("name","A").put("players",5).put("ping",100).put("capacity",8).put("state","match").put("map","factory").put("mode","domination"));
                    sample.put(new JSONObject().put("code","222").put("name","B").put("players",1).put("ping",10).put("capacity",8).put("state","hub"));
                    setField(browser,"entries",sample);setField(browser,"sortColumn","ping");setField(browser,"descending",false);
                    invoke(browser,"renderRows",new Class[]{});assertFirstServer(browser,"server-222");
                    invoke(browser,"sortBy",new Class[]{String.class},"players");assertFirstServer(browser,"server-111");
                    invoke(browser,"sortBy",new Class[]{String.class},"players");assertFirstServer(browser,"server-222");
                    invoke(browser,"sortBy",new Class[]{String.class},"name");assertFirstServer(browser,"server-111");
                    invoke(browser,"sortBy",new Class[]{String.class},"name");assertFirstServer(browser,"server-222");
                    setField(browser,"entries",original);setField(browser,"sortColumn","ping");setField(browser,"descending",false);invoke(browser,"updateHeaders",new Class[]{});invoke(browser,"renderRows",new Class[]{});
                    System.out.println("CLICKABLE_COLUMNS_ASCENDING_DESCENDING_PASS");break;
                case "browser-select-first":
                    Object browserMenu=BrainOutClient.getInstance().topState().topMenu();org.json.JSONArray rooms=(org.json.JSONArray)field(browserMenu,"entries");
                    if(rooms.length()==0)throw new AssertionError("No room for selection");
                    setField(browserMenu,"selectedCode",rooms.getJSONObject(0).getString("code"));invoke(browserMenu,"renderRows",new Class[]{});break;
                case "lan-ui": BrainOutClient.getInstance().topState().pushMenu(new HubPanel(true)); break;
                case "radio-ui": BrainOutClient.getInstance().topState().pushMenu(new RadioMenu()); break;
                case "radio-sync": HubRadio.setSynchronized(command.getBoolean("enabled")); break;
                case "radio-seek": HubRadio.command(new JSONObject().put("op","seek").put("position",35)); break;
                case "radio-check":
                    com.desertkun.brainout.data.Map roomMap=game.getPlayerData().getMap();
                    for(int x:new int[]{17,21})for(int y:new int[]{20,21})
                        if(roomMap.getBlock(x,y,1)!=null)throw new AssertionError("Ladder obstruction "+x+","+y);
                    if(roomMap.getBlock(19,21,1)==null)throw new AssertionError("Ladder missing");
                    if(HubRadioSpatial.attenuation(30)>=HubRadioSpatial.attenuation(5))throw new AssertionError("Radio distance attenuation");
                    break;
                case "pop": BrainOutClient.getInstance().topState().topMenu().pop(); break;
                case "publish": HomeHub.query("steam-publish",new JSONObject(), r -> System.out.println("PUBLISHED "+r)); break;
                case "close-steam":
                    HomeHub.query("steam-close",new JSONObject(), r -> {}); break;
                case "join": HomeHub.changeHost(command.getString("endpoint")); break;
                case "home": HomeHub.changeHost("home"); break;
                case "match": HomeHub.query("match",new JSONObject().put("map","factory").put("mode","domination"), r -> System.out.println("MATCH_STARTED")); break;
                case "return": HomeHub.endMatch(); break;
                case "shot":
                    Pixmap p=ScreenUtils.getFrameBufferPixmap(0,0,Gdx.graphics.getWidth(),Gdx.graphics.getHeight());
                    PixmapIO.writePNG(Gdx.files.absolute(folder.resolve(command.getString("name")+".png").toString()),p,-1,true);p.dispose();break;
                case "quit": done=true;Gdx.app.exit();break;
                default: throw new IllegalArgumentException(action);
            }
            write("ack.json",new JSONObject().put("id",id));
        } catch(Throwable ex) {
            ex.printStackTrace();
            try {write("failure.json",new JSONObject().put("error",ex.toString()));}catch(Exception ignored){}
        }
    }
    static Object field(Object target,String name)throws Exception{java.lang.reflect.Field f=target.getClass().getDeclaredField(name);f.setAccessible(true);return f.get(target);}
    static void setField(Object target,String name,Object value)throws Exception{java.lang.reflect.Field f=target.getClass().getDeclaredField(name);f.setAccessible(true);f.set(target,value);}
    static Object invoke(Object target,String name,Class[] types,Object...args)throws Exception{java.lang.reflect.Method m=target.getClass().getDeclaredMethod(name,types);m.setAccessible(true);return m.invoke(target,args);}
    static void assertFirstServer(Object browser,String expected)throws Exception{com.badlogic.gdx.scenes.scene2d.ui.Table rows=(com.badlogic.gdx.scenes.scene2d.ui.Table)field(browser,"rows");if(!expected.equals(rows.getChildren().first().getName()))throw new AssertionError("Wrong sort order");}
}
