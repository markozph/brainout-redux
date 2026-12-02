package com.desertkun.brainout.server.http;

import com.badlogic.gdx.utils.ObjectMap;
import com.desertkun.brainout.BrainOutServer;
import com.desertkun.brainout.client.*;
import com.desertkun.brainout.content.Team;
import com.desertkun.brainout.content.SpectatorTeam;
import com.desertkun.brainout.online.RoomSettings;
import com.sun.net.httpserver.*;
import org.json.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.*;

/** Local, per-process authenticated control. Never forwarded to Steam guests. */
public final class ReduxAdminHandler implements HttpHandler {
    private static volatile int botTarget = -1;
    private static volatile boolean teamSwitch = true;
    private static boolean changingBots;
    private final String key = System.getenv("BRAINOUT_REDUX_ADMIN");
    private final JSONObject initial;
    private final HashMap<String, String> desired = new HashMap<>();
    private final Set<Client> assigned = Collections.newSetFromMap(new IdentityHashMap<>());
    private final ScheduledExecutorService timer = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "Redux lobby control"); t.setDaemon(true); return t;
    });
    private boolean initialized;
    private final java.util.concurrent.atomic.AtomicBoolean tickPending = new java.util.concurrent.atomic.AtomicBoolean();

    public ReduxAdminHandler() {
        String env = System.getenv("BRAINOUT_REDUX_LOBBY");
        initial = env == null || env.isEmpty() ? new JSONObject() : new JSONObject(env);
        if (key != null) timer.scheduleAtFixedRate(() -> {
            if (tickPending.compareAndSet(false, true)) BrainOutServer.PostRunnable(() -> {
                try { maintain(); } finally { tickPending.set(false); }
            });
        }, 1, 1, TimeUnit.SECONDS);
    }
    public void close() { timer.shutdownNow(); }
    public static boolean canSwitchTeam() { return teamSwitch; }

    private static List<Client> clients() {
        List<Client> result = new ArrayList<>();
        for (ObjectMap.Entry<Integer, Client> e : new ObjectMap.Entries<>(BrainOutServer.Controller.getClients()))
            result.add(e.value);
        return result;
    }
    private static List<Team> teams() {
        List<Team> result = new ArrayList<>();
        for (Team team : BrainOutServer.Controller.getTeams())
            if (team != null && !(team instanceof SpectatorTeam)) result.add(team);
        return result;
    }
    /** Exact bot count, capped by free player slots; training dummies are exempt. */
    public static boolean ensureBots() {
        if (botTarget < 0) return false;
        if (changingBots || BrainOutServer.Controller.getGameMode() == null) return true;
        changingBots = true;
        try {
            ClientList list = BrainOutServer.Controller.getClients();
            List<Team> teams = teams();
            if (teams.isEmpty()) return true;
            List<Client> bots = new ArrayList<>();
            int humans = 0;
            for (Client c : clients()) {
                if (c instanceof TrainingDummyClient) continue;
                if (c instanceof BotClient) bots.add(c);
                else if (c instanceof PlayerClient) humans++;
            }
            int target = Math.min(botTarget, Math.max(0, list.getMaxPlayers() - humans));
            while (bots.size() > target) {
                Client c = bots.remove(bots.size() - 1);
                if (c.isAlive()) c.kill(false, true);
                list.releaseClient(c, false);
            }
            for (int i = bots.size(); i < target; i++) {
                Team best = teams.get(0);
                for (Team team : teams) if (list.getClients(team).size < list.getClients(best).size) best = team;
                BotClient bot = list.newBotClient(best);
                if (bot == null) break;
                bot.init();
            }
        } finally { changingBots = false; }
        return true;
    }
    private void maintain() {
        if (BrainOutServer.Controller == null || BrainOutServer.Controller.getGameMode() == null) return;
        if (!initialized) {
            initialized = true;
            botTarget = initial.optInt("bots", -1);
            teamSwitch = initial.optBoolean("team_switch", true);
            if (initial.has("autobalance"))
                BrainOutServer.Controller.getClients().getAutobalance().setEnabled(initial.getBoolean("autobalance"));
            JSONObject selections = initial.optJSONObject("teams");
            if (selections != null) for (String account : selections.keySet()) desired.put(account, selections.getString(account));
        }
        List<Client> current = clients();
        assigned.retainAll(current);
        for (Client c : current) if (c instanceof PlayerClient && c.isInitialized() && c.getTeam() != null && !assigned.contains(c)) {
            String account = ((PlayerClient)c).getAccount();
            String team = desired.get(account);
            if (team != null && !team.equals("auto")) {
                for (Team allowed : teams()) if (allowed.getID().equals(team)) { move(c, team); break; }
            }
            assigned.add(c);
        }
        ensureBots();
    }
    private void move(Client c, String id) {
        List<Team> available = teams();
        Team target = null;
        if (id.equals("auto") && !available.isEmpty()) {
            target = available.get(0);
            for (Team team : available)
                if (BrainOutServer.Controller.getClients().getClients(team).size < BrainOutServer.Controller.getClients().getClients(target).size) target = team;
        } else for (Team team : available) if (team.getID().equals(id)) target = team;
        if (target == null) throw new IllegalArgumentException("Команда недоступна в этом режиме.");
        if (c.getTeam() != target) {
            BrainOutServer.Controller.getClients().setClientTeam(c, target, true, false);
            if (c.isAlive()) c.kill(false, true);
        }
    }
    private JSONObject execute(JSONObject args) {
        maintain();
        String op = args.optString("op", "state");
        if (op.equals("configure")) {
            int bots = args.getInt("bots");
            if (bots < 0 || bots > 30) throw new IllegalArgumentException("Некорректное число ботов.");
            botTarget = bots;
            teamSwitch = args.getBoolean("team_switch");
            BrainOutServer.Controller.getClients().getAutobalance().setEnabled(args.getBoolean("autobalance"));
            ensureBots();
        } else if (op.equals("kick") || op.equals("team")) {
            String account = args.optString("account", "");
            boolean found = false;
            for (Client c : clients()) {
                boolean match = c instanceof PlayerClient && !account.isEmpty() && account.equals(((PlayerClient)c).getAccount());
                if (!account.isEmpty() && !match || account.isEmpty() && c.getId() != args.optInt("id", -1)) continue;
                found = true;
                if (op.equals("kick")) c.kick("Исключён хозяином сервера");
                else {
                    move(c, args.getString("team"));
                    if (!account.isEmpty()) desired.put(account, args.getString("team"));
                }
            }
            if (!found && op.equals("team")) throw new IllegalArgumentException("Игрок уже вышел.");
        } else if (op.equals("balance")) {
            List<Team> available = teams();
            if (available.size() < 2) throw new IllegalArgumentException("В этом режиме нет двух команд.");
            int i = 0;
            for (Client c : clients()) if (!(c instanceof TrainingDummyClient) && c.getTeam() != null) {
                Team team = available.get(i++ % available.size()); move(c, team.getID());
                if (c instanceof PlayerClient) desired.put(((PlayerClient)c).getAccount(), team.getID());
            }
        } else if (!op.equals("state")) throw new IllegalArgumentException("Неизвестная команда.");
        JSONArray people = new JSONArray();
        for (Client c : clients()) {
            if (c instanceof TrainingDummyClient) continue;
            people.put(new JSONObject().put("id", c.getId()).put("name", c.getName())
                .put("account", c instanceof PlayerClient ? ((PlayerClient)c).getAccount() : "")
                .put("bot", c instanceof BotClient).put("team", c.getTeam() == null ? "auto" : c.getTeam().getID())
                .put("ping", c instanceof PlayerClient ? ((PlayerClient)c).getPing() : 0));
        }
        RoomSettings settings = BrainOutServer.Controller.getRoomSettings();
        return new JSONObject().put("players", people).put("bots", botTarget)
            .put("defines", new JSONObject().put("primary", BrainOutServer.PackageMgr.getDefine("primary", "enabled"))
                .put("secondary", BrainOutServer.PackageMgr.getDefine("secondary", "enabled")))
            .put("autobalance", BrainOutServer.Controller.getClients().getAutobalance().isEnabled())
            .put("map", settings.getMap().isDefined() ? settings.getMap().getValue() : "")
            .put("mode", settings.getMode().isDefined() ? settings.getMode().getValue() : "");
    }
    @Override public void handle(HttpExchange exchange) throws IOException {
        String supplied = exchange.getRequestHeaders().getFirst("X-Redux-Admin");
        if (!exchange.getRemoteAddress().getAddress().isLoopbackAddress() || key == null || supplied == null ||
            !MessageDigest.isEqual(key.getBytes(StandardCharsets.UTF_8), supplied.getBytes(StandardCharsets.UTF_8))) {
            exchange.sendResponseHeaders(403, -1); exchange.close(); return;
        }
        int status = 200; JSONObject result;
        try {
            if (!exchange.getRequestMethod().equals("POST") || !exchange.getRequestURI().getPath().equals("/redux-admin")) throw new IllegalArgumentException();
            byte[] data = exchange.getRequestBody().readNBytes(16385);
            if (data.length > 16384) throw new IllegalArgumentException();
            JSONObject args = new JSONObject(new String(data, StandardCharsets.UTF_8));
            CompletableFuture<JSONObject> future = new CompletableFuture<>();
            BrainOutServer.PostRunnable(() -> {
                if (future.isCancelled()) return;
                try { future.complete(execute(args)); } catch (Exception e) { future.completeExceptionally(e); }
            });
            try { result = future.get(3, TimeUnit.SECONDS); }
            catch (TimeoutException e) { future.cancel(false); throw e; }
        } catch (Exception e) {
            status = 400;
            Throwable reason = e instanceof ExecutionException ? e.getCause() : e;
            result = new JSONObject().put("error", reason.getMessage() == null ? "Сервер ещё не готов." : reason.getMessage());
        }
        byte[] body = result.toString().getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
        exchange.sendResponseHeaders(status, body.length);
        exchange.getResponseBody().write(body); exchange.close();
    }
}
