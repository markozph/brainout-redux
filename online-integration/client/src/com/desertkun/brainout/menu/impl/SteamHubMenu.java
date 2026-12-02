package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.scenes.scene2d.Actor;
import com.badlogic.gdx.scenes.scene2d.InputEvent;
import com.badlogic.gdx.scenes.scene2d.utils.ClickListener;
import com.badlogic.gdx.scenes.scene2d.ui.*;
import com.badlogic.gdx.scenes.scene2d.utils.ChangeListener;
import com.badlogic.gdx.graphics.Color;
import com.badlogic.gdx.utils.Scaling;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.menu.Menu;
import org.json.*;
import java.util.*;
import java.util.List;

/** Public Steam rooms. The local host has its own lobby outside this list. */
public final class SteamHubMenu extends Menu {
    private Table rows;
    private Label status;
    private TextField search;
    private SelectBox<String> state;
    private final Map<String, TextButton> headers = new HashMap<>();
    private String sortColumn = "ping";
    private boolean descending;
    private JSONArray entries = new JSONArray();
    private boolean closed, loading;
    private float refreshIn;
    private String selectedCode="";
    private Label selection;
    private Label selectedTitle;
    private Table selectedPreview;
    private TextButton join,create;

    static Label text(String value) { return new Label(value,BrainOutClient.Skin,"title-small"); }
    static TextButton action(String value,Runnable callback) {
        TextButton button=new TextButton(value,BrainOutClient.Skin,"button-default");
        button.addListener(new ClickListener(){public void clicked(InputEvent event,float x,float y){
            if(button.isDisabled())return;Menu.playSound(MenuSound.select);callback.run();
        }});
        return button;
    }
    static String mode(String id) {
        switch (id) {
            case "normal": return "Командный бой";
            case "deathmatch": return "Все против всех";
            case "gungame": return "Гонка вооружений";
            case "ctf": return "Захват флага";
            case "domination": return "Превосходство";
            case "assault": return "Штурм";
            case "foxhunt": return "Охота";
            case "zombie": return "Зомби";
            case "duel": return "Дуэль";
            default: return id.isEmpty() ? "Случайный режим" : id;
        }
    }
    static String shortText(String s, int max) { return s.length() > max ? s.substring(0, max - 1) + "…" : s; }
    static String mapName(String id) {
        String key = "MAP_" + id.toUpperCase(Locale.ROOT);
        return com.desertkun.brainout.L.has(key) ? com.desertkun.brainout.L.get(key) : id;
    }
    static String presetName(String id) {
        if (id.isEmpty()) return "Стандартные правила";
        switch (id) {
            case "gepard-only": return "Гепард";
            case "xm8-only": return "XM8";
            case "xm8-gepard": return "XM8 и Гепард";
            case "g11-only": return "G11";
        }
        String title = com.desertkun.brainout.ClientConstants.Presets.PRESETS.get(id);
        return title != null && com.desertkun.brainout.L.has(title) ? com.desertkun.brainout.L.get(title) : id;
    }
    public Table createUI() {
        Table box = new Table(BrainOutClient.Skin);
        box.setBackground("form-default");box.pad(16); box.defaults().padBottom(10);
        Table heading = new Table();
        heading.add(new Label("СЕРВЕРЫ REDUX", BrainOutClient.Skin, "title-yellow")).expandX().left();
        heading.add(text("STEAM  /  ОНЛАЙН")).right();
        box.add(heading).width(830).pad(14).row();
        Table selectedPanel=new Table(BrainOutClient.Skin);selectedPanel.setBackground("form-gray");selectedPanel.pad(12);
        selectedPreview=new Table();selectedPanel.add(selectedPreview).size(76).padRight(12);
        Table selectedInfo=new Table();
        Label tag=new Label("ВЫБРАННЫЙ СЕРВЕР",BrainOutClient.Skin,"title-level");selectedInfo.add(tag).left().row();
        selectedTitle=text("Выберите сервер в списке");selectedTitle.setEllipsis(true);selectedInfo.add(selectedTitle).width(510).height(30).left().row();
        selection=new Label("Здесь появится информация о подключении",BrainOutClient.Skin,"title-gray");selection.setWrap(true);selectedInfo.add(selection).width(510).height(42).left();
        selectedPanel.add(selectedInfo).expandX().fillX();join=action("Войти",this::connectSelected);join.setDisabled(true);selectedPanel.add(join).width(150).height(40).padLeft(12);
        box.add(selectedPanel).width(830).row();
        Table filters = new Table(); filters.defaults().padRight(8).height(32);
        search = new TextField("", BrainOutClient.Skin, "edit-default");
        search.setMessageText("Найти сервер, хозяина или карту");
        state = new SelectBox<>(BrainOutClient.Skin, "select-default"); state.setItems("Все серверы", "В хабе", "В матче", "Есть места");
        ChangeListener filter = new ChangeListener() { public void changed(ChangeEvent e, Actor a) { renderRows(); } };
        search.addListener(filter); state.addListener(filter);
        filters.add(search).width(588); filters.add(state).width(230);
        box.add(filters).row();
        Table columns = new Table();
        column(columns,"name","СЕРВЕР / ХОЗЯИН",330);
        column(columns,"state","СОСТОЯНИЕ / КАРТА",270);
        column(columns,"players","ИГРОКИ",110); column(columns,"ping","ПИНГ",110);
        updateHeaders();
        box.add(columns).padTop(12).row();
        rows = new Table(BrainOutClient.Skin); rows.top();
        ScrollPane scroll = new ScrollPane(rows, BrainOutClient.Skin, "scroll-default"); scroll.setFadeScrollBars(false);
        box.add(scroll).width(830).height(220).row();setScrollFocus(scroll);
        status = text("Поиск серверов…"); box.add(status).left().row();
        Table actions = new Table(); actions.defaults().height(36).pad(4);
        create=action(HomeHub.OWNER?"Создать сервер":"Текущее лобби",()->pushMenu(new ServerLobbyMenu(HomeHub.OWNER)));actions.add(create).width(230);
        actions.add().expandX();
        actions.add(action("Обновить", this::refresh)).width(150);
        actions.add(action("Назад", this::pop)).width(120);
        box.add(actions).width(830).row(); refresh(); return box;
    }
    private void column(Table columns,String key,String title,float width) {
        TextButton header=action(title,()->sortBy(key)); header.setName("sort-"+key);
        headers.put(key,header);columns.add(header).width(width).height(28).padRight(2);
    }
    private void sortBy(String key) {
        if(sortColumn.equals(key)) descending=!descending;
        else {sortColumn=key;descending=key.equals("players");}
        updateHeaders();renderRows();
    }
    private void updateHeaders() {
        for(Map.Entry<String,TextButton> entry:headers.entrySet()) {
            String key=entry.getKey();String title=key.equals("name")?"СЕРВЕР / ХОЗЯИН":key.equals("state")?"СОСТОЯНИЕ / КАРТА":key.equals("players")?"ИГРОКИ":"ПИНГ";
            entry.getValue().setText(title+(sortColumn.equals(key)?descending?" v":" ^":""));
            entry.getValue().getLabel().setColor(sortColumn.equals(key)?1:.72f,sortColumn.equals(key)?.8f:.72f,sortColumn.equals(key)?.3f:.72f,1);
        }
    }
    private void renderRows() {
        if (rows == null) return;
        rows.clear();
        List<JSONObject> visible = new ArrayList<>();
        String query = search.getText().trim().toLowerCase(Locale.ROOT);
        for (int i = 0; i < entries.length(); i++) {
            JSONObject r = entries.getJSONObject(i);
            if (r.optBoolean("own")) continue;
            String haystack = r.optString("name") + " " + r.optString("host_name") + " " + r.optString("map") + " " + mapName(r.optString("map")) + " " + mode(r.optString("mode"));
            if (!haystack.toLowerCase(Locale.ROOT).contains(query)) continue;
            boolean match = "match".equals(r.optString("state"));
            int filter = state.getSelectedIndex();
            if (filter == 1 && match || filter == 2 && !match || filter == 3 && r.optInt("players") >= r.optInt("capacity", 16)) continue;
            visible.add(r);
        }
        visible.sort((a, b) -> {
            int order;
            if(sortColumn.equals("players")) order=Integer.compare(a.optInt("players"),b.optInt("players"));
            else if(sortColumn.equals("name"))order=a.optString("name").compareToIgnoreCase(b.optString("name"));
            else if(sortColumn.equals("state"))order=(a.optString("state")+mode(a.optString("mode"))+mapName(a.optString("map"))).compareToIgnoreCase(b.optString("state")+mode(b.optString("mode"))+mapName(b.optString("map")));
            else {
                int ap=a.optInt("ping",-1),bp=b.optInt("ping",-1);
                if(ap<0||bp<0)return ap<0&&bp<0?a.optString("name").compareToIgnoreCase(b.optString("name")):ap<0?1:-1;
                order=Integer.compare(ap,bp);
            }
            return order==0?a.optString("name").compareToIgnoreCase(b.optString("name")):descending?-order:order;
        });
        for (JSONObject r : visible) {
            Table content = new Table();
            Table title = new Table();
            Table identity=new Table();
            if("match".equals(r.optString("state"))) {
                Image preview=com.desertkun.brainout.menu.ui.MapIcons.create(r.optString("map"));preview.setScaling(Scaling.fit);
                identity.add(preview).size(52).padRight(8);
            } else {Table badge=new Table(BrainOutClient.Skin);badge.setBackground("form-gray");badge.add(text("ХАБ"));identity.add(badge).size(52).padRight(8);}
            title.add(text(shortText(r.optString("name", "Хаб"), 25))).left().row();
            Label host = text(shortText(r.optString("host_name", "—"), 27)); host.setColor(.64f, .66f, .68f, 1);
            title.add(host).left(); identity.add(title).width(250).left();content.add(identity).width(320).left();
            Table info = new Table(); boolean match = "match".equals(r.optString("state"));
            Label activity = text(match ? mode(r.optString("mode")) : "Хаб / ожидание");
            activity.setColor(match ? .93f : .65f, match ? .76f : .83f, .45f, 1);
            info.add(activity).left().row(); info.add(text(shortText(match ? mapName(r.optString("map", "—")) : "Комната хозяина", 29))).left();
            content.add(info).width(265).left();
            content.add(text(r.optInt("players") + " / " + r.optInt("capacity", 16))).width(100);
            int ping = r.optInt("ping", -1);
            Label latency = text(ping < 0 ? "—" : ping + " мс");
            latency.setColor(ping < 0 ? .55f : ping < 100 ? .65f : 1, ping < 0 ? .55f : ping < 200 ? .85f : .45f, .55f, 1);
            content.add(latency).width(100);
            TextButton row = action("", () -> { selectedCode=r.getString("code");renderRows(); });
            TextButton.TextButtonStyle rowStyle=new TextButton.TextButtonStyle(row.getStyle());rowStyle.checked=BrainOutClient.Skin.getDrawable("form-gray");row.setStyle(rowStyle);row.setChecked(selectedCode.equals(r.getString("code")));
            row.setName("server-"+r.getString("code"));
            row.clearChildren(); row.add(content).pad(8);
            row.setDisabled(r.optInt("players") >= r.optInt("capacity", 16));
            rows.add(row).width(810).height(72).padBottom(4).row();
        }
        if (visible.isEmpty()) rows.add(text(entries.length() == 0 ? "Других открытых серверов пока нет" : "Нет серверов по выбранным условиям")).pad(45);
        if (status != null) status.setText("Серверов: " + visible.size() + "   ·   Нажмите на заголовок, чтобы изменить порядок");
        if(join!=null) {
            JSONObject chosen=null;for(JSONObject r:visible)if(r.getString("code").equals(selectedCode))chosen=r;
            join.setDisabled(chosen==null||chosen.optInt("players")>=chosen.optInt("capacity",16));
            selectedPreview.clear();
            selectedTitle.setText(chosen==null?"Выберите сервер в списке":chosen.optString("name"));
            if(chosen!=null&&"match".equals(chosen.optString("state"))){Image image=com.desertkun.brainout.menu.ui.MapIcons.create(chosen.optString("map"));image.setScaling(Scaling.fit);selectedPreview.add(image).size(76);}
            else selectedPreview.add(new Label(chosen==null?"?":"ХАБ",BrainOutClient.Skin,"title-yellow"));
            selection.setText(chosen==null?"Выберите строку, затем нажмите «Войти».":"Хозяин: "+shortText(chosen.optString("host_name"),25)+"  ·  "+chosen.optInt("players")+" / "+chosen.optInt("capacity",16)+" игроков\n"+("match".equals(chosen.optString("state"))?mode(chosen.optString("mode"))+" / "+mapName(chosen.optString("map")):"Хаб · ожидание матча"));
        }
    }
    private void connectSelected(){if(selectedCode.isEmpty()||join.isDisabled())return;pop();HomeHub.changeHost("steam:"+selectedCode);}
    private void refresh() {
        if (closed || loading) return;
        refreshIn = 5;
        loading = HomeHub.query("steam-browse", new JSONObject(), result -> {
            loading = false; if (closed) return;
            entries = result.optJSONArray("rooms"); if (entries == null) entries = new JSONArray();
            if(create!=null)create.setText(HomeHub.OWNER?("host".equals(result.optString("mode"))?"Мой сервер":"Создать сервер"):"Текущее лобби");
            renderRows();
        }, error -> { loading = false; if (!closed) status.setText(error); });
    }
    public void act(float dt) { super.act(dt); refreshIn -= dt; if (refreshIn <= 0 && !loading && BrainOutClient.getInstance().topState().topMenu() == this) refresh(); }
    public Object navigationKey() { return "steam-browser"; }
    public boolean lockInput() { return true; }
    public boolean escape() { pop(); return true; }
    public void onRelease() { closed = true; super.onRelease(); }
}
