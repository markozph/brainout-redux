package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.scenes.scene2d.Actor;
import com.badlogic.gdx.scenes.scene2d.ui.*;
import com.badlogic.gdx.scenes.scene2d.utils.ChangeListener;
import com.badlogic.gdx.utils.Scaling;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.menu.Menu;
import com.desertkun.brainout.menu.popups.ConfirmationPopup;
import org.json.*;
import java.util.*;
import java.util.List;

/** Shared roster; host controls are authorized again on the backend. */
public final class ServerLobbyMenu extends Menu {
    private Table body, footer;
    private Label title, status;
    private Label serverState;
    private final Map<String,TextButton> tabButtons=new LinkedHashMap<>();
    private JSONObject snapshot;
    private String tab = "players";
    private boolean closed, loading, building;
    private float refreshIn;
    private TextField name;
    private SelectBox<String> mode, preset, balance, switching;
    private NumberControl capacity, bots;
    private Label presetDescription;
    private Table mapCard;
    private String selectedMap = "";
    private List<String> mapIds, modeIds, presetIds;
    public ServerLobbyMenu() {}
    public ServerLobbyMenu(boolean creating) { if (creating) tab = "settings"; }
    private static Label text(String s) { return SteamHubMenu.text(s); }
    private static SelectBox<String> select(String... choices) {
        SelectBox<String> box = new SelectBox<>(BrainOutClient.Skin, "select-default"); box.setItems(choices); return box;
    }
    public Table createUI() {
        Table box = new Table(BrainOutClient.Skin); box.setBackground("form-default");box.pad(16); box.defaults().padBottom(10);
        title = new Label("ЛОББИ СЕРВЕРА", BrainOutClient.Skin, "title-yellow");
        serverState=new Label("ЛИЧНЫЙ ХАБ",BrainOutClient.Skin,"title-gray");
        Table header=new Table();header.add(title).width(550).expandX().left();header.add(serverState).right();box.add(header).width(830).height(32).row();
        Table tabs = new Table(); tabs.defaults().height(32).pad(4);
        addTab(tabs,"players","Игроки и команды");addTab(tabs,"settings","Настройки матча");
        if (HomeHub.OWNER) addTab(tabs,"bans","Заблокированные");
        box.add(tabs).row();
        body = new Table(BrainOutClient.Skin); body.top();
        box.add(body).width(830).height(365).row();
        status = new Label("Загрузка лобби…",BrainOutClient.Skin,"title-gray"); box.add(status).left().row();
        footer = new Table(); box.add(footer).row();
        query(new JSONObject()); return box;
    }
    private void addTab(Table tabs,String id,String name){TextButton b=SteamHubMenu.action(name,()->page(id));tabButtons.put(id,b);tabs.add(b).width(255);}
    private void page(String id) { tab = id; renderContent(); }
    private void query(JSONObject args) {
        if (closed || loading) return;
        refreshIn = 3;
        loading = HomeHub.query("server", args, result -> {
            loading = false; if (closed) return;
            snapshot = result; renderContent();
        }, error -> { loading = false; if (!closed) status.setText(error); });
    }
    private void renderContent() {
        if (snapshot == null || closed) return;
        building = true;
        JSONObject settings = snapshot.getJSONObject("settings");
        boolean owner = snapshot.optBoolean("owner"), running = snapshot.optBoolean("running");
        title.setText(SteamHubMenu.shortText(settings.getString("name"), 60));
        boolean published=snapshot.optBoolean("published");
        serverState.setText(published?"СЕРВЕР ОТКРЫТ":"ЛИЧНЫЙ ХАБ");
        for(Map.Entry<String,TextButton> entry:tabButtons.entrySet())entry.getValue().getLabel().setColor(entry.getKey().equals(tab)?1:.63f,entry.getKey().equals(tab)?.82f:.67f,entry.getKey().equals(tab)?.48f:.7f,1);
        JSONObject current = snapshot.optJSONObject("current");
        status.setText(running ? "Матч  ·  " + SteamHubMenu.mode(current == null ? settings.optString("mode") : current.optString("mode")) + "  ·  " +
            SteamHubMenu.mapName(current == null ? settings.optString("map") : current.optString("map")) : (published?"ДОСТУПЕН ДЛЯ ГОСТЕЙ":"НЕ ВИДЕН В БРАУЗЕРЕ")+"  ·  "+snapshot.optInt("human_count",1)+" / "+settings.getInt("capacity")+" игроков");
        body.clear(); footer.clear(); footer.defaults().height(34).pad(4);
        if (tab.equals("settings")) settingsPage(settings, owner, running);
        else if (tab.equals("bans")) bansPage();
        else playersPage(settings, owner);
        if (owner) {
            TextButton publish = SteamHubMenu.action("Открыть сервер", () -> applyThen(() -> {
                HomeHub.query("steam-publish", new JSONObject(), result -> {
                    snapshot.put("published", true); renderContent(); status.setText("Сервер открыт в браузере Steam");
                });
            }));
            if(!published)footer.add(publish).width(190);
            footer.add(SteamHubMenu.action(running ? "Завершить матч" : "Начать матч", () -> {
                if (running) pushMenu(new ConfirmationPopup("Завершить матч и вернуть всех в хаб?") {
                    public void yes() { HomeHub.endMatch(); }
                });
                else applyThen(() -> HomeHub.query("match", new JSONObject(), result -> pop()));
            })).width(190);
            if(published)footer.add(SteamHubMenu.action("Закрыть сервер", () -> pushMenu(new ConfirmationPopup("Закрыть Steam-сервер? Гости вернутся в свои хабы.") {
                public void yes() { HomeHub.query("steam-close", new JSONObject(), r -> {snapshot.put("published", false);renderContent();status.setText("Steam-сервер закрыт");}); }
            }))).width(170);
        } else {
            JSONObject me = null; JSONArray players = snapshot.getJSONArray("players");
            for (int i = 0; i < players.length(); i++) if (players.getJSONObject(i).getString("account").equals(snapshot.optString("me"))) me = players.getJSONObject(i);
            final boolean ready = me != null && me.optBoolean("ready");
            footer.add(SteamHubMenu.action(ready ? "Не готов" : "Готов к матчу", () -> query(new JSONObject().put("op", "ready").put("ready", !ready)))).width(220);
        }
        footer.add(SteamHubMenu.action("Назад", this::pop)).width(110);
        building = false;
    }
    private void playersPage(JSONObject settings, boolean owner) {
        Table top = new Table();
        JSONArray people = snapshot.getJSONArray("players");
        int humans = 0; for (int i=0;i<people.length();i++) if (!people.getJSONObject(i).optBoolean("bot")) humans++;
        top.add(text("Игроки: " + humans + " / " + settings.getInt("capacity") + "    Боты: " + settings.getInt("bots"))).expandX().left();
        if (owner) top.add(SteamHubMenu.action("Распределить поровну", () -> query(new JSONObject().put("op", "balance")))).width(230).height(30);
        body.add(top).width(810).row();
        if (owner) {
            Table tools = new Table(); tools.defaults().height(28).pad(3);
            tools.add(text("Боты:")).padRight(10);
            TextButton remove = SteamHubMenu.action("-", () -> changeBots(-1));
            remove.setDisabled(settings.getInt("bots") == 0); tools.add(remove).width(45);
            tools.add(text(String.valueOf(settings.getInt("bots")))).width(35);
            TextButton add = SteamHubMenu.action("+", () -> changeBots(1));
            add.setDisabled(settings.getInt("bots") >= snapshot.optInt("bot_limit",Math.max(0,settings.getInt("capacity")-1))); tools.add(add).width(45);
            tools.add(text(settings.getBoolean("autobalance") ? "Автобаланс: ВКЛ" : "Автобаланс: ВЫКЛ")).padLeft(24);
            body.add(tools).left().row();
        }
        Table rows = new Table(); rows.top();
        for (int i=0;i<people.length();i++) {
            JSONObject p = people.getJSONObject(i);
            String account = p.getString("account"); boolean host = p.optBoolean("host"), bot = p.optBoolean("bot");
            Table row = new Table(BrainOutClient.Skin); row.setBackground("form-gray"); row.defaults().pad(5);
            String suffix = host ? "  [ХОЗЯИН]" : bot ? "  [БОТ]" : p.optBoolean("ready") ? "  [ГОТОВ]" : "";
            row.add(text(SteamHubMenu.shortText(p.optString("name"), 25) + suffix)).width(315).left();
            SelectBox<String> team = select("Авто", "Синие", "Зелёные");
            String selected = p.optString("team"); team.setSelectedIndex(selected.equals("team-blue") ? 1 : selected.equals("team-green") ? 2 : 0);
            boolean self = account.equals(snapshot.optString("me"));
            team.setDisabled(!owner && (!self || !settings.getBoolean("team_switch")));
            team.addListener(new ChangeListener() { public void changed(ChangeEvent e, Actor a) {
                if (!building) query(new JSONObject().put("op", "team").put("account", account)
                    .put("team", new String[]{"auto", "team-blue", "team-green"}[team.getSelectedIndex()]));
            }});
            row.add(team).width(140).height(30);
            int ping = p.optInt("ping", -1); row.add(text(bot ? "БОТ" : ping < 0 ? "—" : ping + " мс")).width(70);
            if (owner && !host && !bot) {
                row.add(SteamHubMenu.action("Кик", () -> confirm("kick", account, p.optString("name")))).width(78).height(30);
                row.add(SteamHubMenu.action("Бан", () -> confirm("ban", account, p.optString("name")))).width(78).height(30);
            } else row.add().width(166);
            rows.add(row).width(805).height(48).padBottom(4).row();
        }
        ScrollPane scroll = new ScrollPane(rows, BrainOutClient.Skin, "scroll-default"); scroll.setFadeScrollBars(false);
        body.add(scroll).width(825).height(owner ? 265 : 305).row();
    }
    private void changeBots(int delta) {
        query(new JSONObject().put("op", "configure").put("settings", new JSONObject().put("bots", snapshot.getJSONObject("settings").getInt("bots") + delta)));
    }
    private void confirm(String op, String account, String player) {
        pushMenu(new ConfirmationPopup((op.equals("ban") ? "Заблокировать " : "Исключить ") + player + "?") {
            public void yes() { query(new JSONObject().put("op", op).put("account", account)); }
        });
    }
    private void bansPage() {
        JSONArray bans = snapshot.getJSONArray("bans"); Table rows = new Table();
        if (bans.length() == 0) rows.add(text("Список заблокированных игроков пуст")).pad(60);
        for (int i=0;i<bans.length();i++) {
            JSONObject ban = bans.getJSONObject(i);
            rows.add(text(SteamHubMenu.shortText(ban.optString("name"), 45))).width(520).left();
            rows.add(SteamHubMenu.action("Разблокировать", () -> query(new JSONObject().put("op", "unban").put("account", ban.getString("account"))))).width(220).height(34).pad(4).row();
        }
        body.add(new ScrollPane(rows, BrainOutClient.Skin, "scroll-default")).width(820).height(340);
    }
    private static final class NumberControl extends Table {
        private int value, minimum, maximum;
        private boolean updating, enabled = true;
        private final Label amount;
        private final TextButton minus, plus;
        private final Slider slider;
        private Runnable changed;
        NumberControl(String title, int minimum, int maximum, int value) {
            super(BrainOutClient.Skin);setBackground("form-default");pad(6);
            this.minimum=minimum;this.maximum=maximum;
            add(new Label(title,BrainOutClient.Skin,"title-gray")).left().expandX();
            minus=SteamHubMenu.action("-",()->setValue(this.value-1));add(minus).size(28);
            amount=text("");amount.setAlignment(com.badlogic.gdx.utils.Align.center);add(amount).width(38);
            plus=SteamHubMenu.action("+",()->setValue(this.value+1));add(plus).size(28).row();
            slider=new Slider(minimum,maximum,1,false,BrainOutClient.Skin,"slider-default");
            add(slider).colspan(4).fillX().height(16).padTop(3);
            slider.addListener(new ChangeListener(){public void changed(ChangeEvent e,Actor a){if(!updating)setValue(Math.round(slider.getValue()));}});
            setValue(value);
        }
        int value(){return value;}
        void setValue(int next) {
            int previous=value;value=Math.max(minimum,Math.min(maximum,next));
            updating=true;slider.setValue(value);updating=false;
            amount.setText(String.valueOf(value));
            minus.setDisabled(!enabled||value<=minimum);plus.setDisabled(!enabled||value>=maximum);
            if(previous!=value&&changed!=null)changed.run();
        }
        void setRange(int min,int max){minimum=min;maximum=Math.max(min,max);updating=true;slider.setRange(minimum,maximum);updating=false;setValue(value);}
        void setEnabled(boolean enabled){this.enabled=enabled;slider.setDisabled(!enabled);setValue(value);}
    }
    private void settingsPage(JSONObject s, boolean owner, boolean running) {
        Table form = new Table(BrainOutClient.Skin);form.setBackground("form-gray");form.pad(12);form.top();
        name = new TextField(s.getString("name"), BrainOutClient.Skin, "edit-default"); name.setMaxLength(48);
        name.setDisabled(!owner);
        Table identity=new Table();identity.add(new Label("Название",BrainOutClient.Skin,"title-gray")).padRight(12);identity.add(name).width(680).height(30);
        form.add(identity).colspan(2).padBottom(8).row();
        JSONObject maps = snapshot.getJSONObject("maps");
        TreeSet<String> modes = new TreeSet<>(); for(String id:maps.keySet()) {JSONArray a=maps.getJSONArray(id);for(int i=0;i<a.length();i++)modes.add(a.getString(i));}
        modeIds = new ArrayList<>(); modeIds.add(""); modeIds.addAll(modes);
        String[] labels = new String[modeIds.size()];for(int i=0;i<labels.length;i++)labels[i]=SteamHubMenu.mode(modeIds.get(i));
        mode = select(labels); mode.setSelectedIndex(Math.max(0,modeIds.indexOf(s.getString("mode"))));
        mode.setDisabled(!owner||running);
        Table modeRow=new Table();modeRow.add(new Label("Режим",BrainOutClient.Skin,"title-gray")).padRight(12);modeRow.add(mode).width(680).height(30);
        form.add(modeRow).colspan(2).padBottom(8).row();
        mapCard=new Table(BrainOutClient.Skin);mapCard.setBackground("form-default");mapCard.pad(8);
        selectedMap=s.optString("map");fillMaps(selectedMap);
        Table options=new Table();options.top();options.defaults().padBottom(5);
        presetIds = new ArrayList<>();presetIds.add("");JSONArray presets=snapshot.getJSONArray("presets");for(int i=0;i<presets.length();i++)presetIds.add(presets.getString(i));
        labels = new String[presetIds.size()];for(int i=0;i<labels.length;i++)labels[i]=SteamHubMenu.presetName(presetIds.get(i));
        preset = select(labels); preset.setSelectedIndex(Math.max(0,presetIds.indexOf(s.getString("preset"))));
        preset.setDisabled(!owner||running);
        Table rules=new Table();rules.add(new Label("Правила",BrainOutClient.Skin,"title-level")).width(95).left();rules.add(preset).width(405).height(30);
        options.add(rules).width(505).row();
        presetDescription=new Label("",BrainOutClient.Skin,"title-gray");presetDescription.setWrap(true);
        options.add(presetDescription).width(495).height(65).left().row();updatePresetDescription();
        preset.addListener(new ChangeListener(){public void changed(ChangeEvent e,Actor a){updatePresetDescription();}});
        int humans=snapshot.optInt("human_count",1);
        capacity=new NumberControl("Места",Math.max(2,humans),32,s.getInt("capacity"));capacity.setName("capacity-control");
        bots=new NumberControl("Боты",0,Math.min(30,Math.max(0,capacity.value()-humans)),s.getInt("bots"));bots.setName("bots-control");
        capacity.changed=()->bots.setRange(0,Math.min(30,Math.max(0,capacity.value()-humans)));
        capacity.setEnabled(owner&&!running);bots.setEnabled(owner);
        Table counts=new Table();counts.add(capacity).width(247).padRight(8);counts.add(bots).width(247);
        options.add(counts).row();
        balance=select("Автобаланс: ВКЛ","Автобаланс: ВЫКЛ");balance.setSelectedIndex(s.getBoolean("autobalance")?0:1);balance.setDisabled(!owner);
        switching=select("Смена команд: можно","Смена команд: хозяин");switching.setSelectedIndex(s.getBoolean("team_switch")?0:1);switching.setDisabled(!owner);
        Table toggles=new Table();toggles.add(balance).width(247).height(30).padRight(8);toggles.add(switching).width(247).height(30);
        options.add(toggles).padTop(3).row();
        options.add(new Label("Боты входят в общий лимит мест.",BrainOutClient.Skin,"title-gray")).width(500).left().padTop(2).row();
        form.add(mapCard).width(258).height(218).padRight(12);form.add(options).width(510).height(218).top().row();
        if(owner)form.add(SteamHubMenu.action("Сохранить",this::save)).colspan(2).width(230).height(30).padTop(8).row();
        body.add(form).width(830).height(365);
        mode.addListener(new ChangeListener(){public void changed(ChangeEvent e,Actor a){if(!building){
            fillMaps(selectedMap);updateModeLimits(owner,running);
        }}});
        updateModeLimits(owner,running);
    }
    private void updateModeLimits(boolean owner,boolean running) {
        boolean duel=modeIds.get(mode.getSelectedIndex()).equals("duel");int humans=snapshot.optInt("human_count",1);
        capacity.setRange(Math.max(2,humans),32);capacity.setEnabled(owner&&!running&&!duel);
        bots.setEnabled(owner&&!duel);preset.setDisabled(!owner||running||duel);
        if(duel){capacity.setValue(2);bots.setValue(0);preset.setSelectedIndex(0);}
        bots.setRange(0,duel?0:Math.min(30,Math.max(0,capacity.value()-humans)));updatePresetDescription();
    }
    private void updatePresetDescription() {
        if(presetDescription==null)return;
        String id=presetIds.get(preset.getSelectedIndex());JSONObject info=snapshot.optJSONObject("preset_info");
        presetDescription.setText(modeIds.get(mode.getSelectedIndex()).equals("duel")?"Дуэль двух игроков. Собственные правила режима, без ботов.":id.isEmpty()?"Обычное снаряжение и правила выбранного режима.":info==null?SteamHubMenu.presetName(id):info.optString(id,SteamHubMenu.presetName(id)));
    }
    private void fillMaps(String selected) {
        String selectedMode=modeIds.get(mode.getSelectedIndex());JSONObject maps=snapshot.getJSONObject("maps");
        mapIds=new ArrayList<>();mapIds.add("");List<String> ids=new ArrayList<>(maps.keySet());Collections.sort(ids);
        for(String id:ids){JSONArray a=maps.getJSONArray(id);boolean ok=selectedMode.isEmpty();for(int i=0;i<a.length();i++)if(a.getString(i).equals(selectedMode))ok=true;if(ok)mapIds.add(id);}
        selectedMap=mapIds.contains(selected)?selected:"";renderMapCard();
    }
    private void renderMapCard() {
        mapCard.clear();
        if(selectedMap.isEmpty()) {Table random=new Table();random.add(new Label("?",BrainOutClient.Skin,"title-yellow"));mapCard.add(random).size(128).row();}
        else {Image image=com.desertkun.brainout.menu.ui.MapIcons.create(selectedMap);image.setScaling(Scaling.fit);mapCard.add(image).size(128).row();}
        Label mapTitle=text(selectedMap.isEmpty()?"Случайная карта":SteamHubMenu.mapName(selectedMap));mapTitle.setWrap(true);mapTitle.setAlignment(com.badlogic.gdx.utils.Align.center);
        mapCard.add(mapTitle).width(250).height(35).padTop(3).row();
        TextButton choose=SteamHubMenu.action("Выбрать карту",this::chooseMap);choose.setDisabled(!snapshot.optBoolean("owner")||snapshot.optBoolean("running"));
        mapCard.add(choose).width(236).height(30).padTop(5).row();
    }
    private void chooseMap() {
        pushMenu(new Menu(){
            public Table createUI(){
                Table box=new Table(BrainOutClient.Skin);box.setBackground("form-default");box.pad(12);
                box.add(new Label("ВЫБОР КАРТЫ",BrainOutClient.Skin,"title-yellow")).pad(8).row();
                Table tiles=new Table();int i=0;
                for(String id:new ArrayList<>(mapIds)){
                    TextButton tile=SteamHubMenu.action("",()->{selectedMap=id;renderMapCard();pop();});tile.clearChildren();
                    if(id.isEmpty())tile.add(new Label("?",BrainOutClient.Skin,"title-yellow")).size(128).row();
                    else {Image image=com.desertkun.brainout.menu.ui.MapIcons.create(id);image.setScaling(Scaling.fit);tile.add(image).size(128).row();}
                    Label label=text(id.isEmpty()?"Случайная":SteamHubMenu.mapName(id));label.setWrap(true);label.setAlignment(com.badlogic.gdx.utils.Align.center);
                    tile.add(label).width(160).height(36);tiles.add(tile).width(174).height(174).pad(4);if(++i%4==0)tiles.row();
                }
                ScrollPane scroll=new ScrollPane(tiles,BrainOutClient.Skin,"scroll-default");setScrollFocus(scroll);
                box.add(scroll).width(750).height(382).row();box.add(SteamHubMenu.action("Назад",this::pop)).width(200).height(32).padTop(10);return box;
            }
            public boolean lockInput(){return true;}public boolean escape(){pop();return true;}
        });
    }
    private void save() {
        save(null);
    }
    private void applyThen(Runnable action) { if (tab.equals("settings")) save(action); else action.run(); }
    private void save(Runnable after) {
        JSONObject settings=new JSONObject().put("name",name.getText().trim()).put("capacity",capacity.value())
            .put("bots",bots.value()).put("mode",modeIds.get(mode.getSelectedIndex()))
            .put("map",selectedMap).put("preset",presetIds.get(preset.getSelectedIndex()))
            .put("autobalance",balance.getSelectedIndex()==0).put("team_switch",switching.getSelectedIndex()==0);
        if (loading) return;
        loading = HomeHub.query("server", new JSONObject().put("op","configure").put("settings",settings), result -> {
            loading=false;if(closed)return;snapshot=result;renderContent();if(after!=null)after.run();
        }, error -> {loading=false;if(!closed)status.setText(error);});
    }
    public void act(float dt){super.act(dt);refreshIn-=dt;if(refreshIn<=0&&!loading&&!tab.equals("settings")&&BrainOutClient.getInstance().topState().topMenu()==this)query(new JSONObject());}
    public Object navigationKey(){return "server-lobby";}
    public boolean lockInput(){return true;}
    public boolean escape(){pop();return true;}
    public void onRelease(){closed=true;super.onRelease();}
}
