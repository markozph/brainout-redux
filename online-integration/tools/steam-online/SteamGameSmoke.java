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
            CSGame game=BrainOutClient.ClientController.getState(CSGame.class);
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
                    java.lang.reflect.Method close = SteamHubMenu.class.getDeclaredMethod("change", String.class);
                    close.setAccessible(true);
                    close.invoke(BrainOutClient.getInstance().topState().topMenu(), "steam-close"); break;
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
}
