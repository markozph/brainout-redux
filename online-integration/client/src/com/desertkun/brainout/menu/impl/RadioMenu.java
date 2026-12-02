package com.desertkun.brainout.menu.impl;

import com.badlogic.gdx.Gdx;
import com.badlogic.gdx.scenes.scene2d.InputEvent;
import com.badlogic.gdx.scenes.scene2d.ui.*;
import com.badlogic.gdx.scenes.scene2d.utils.ClickListener;
import com.badlogic.gdx.utils.Align;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.menu.Menu;
import org.json.JSONArray;
import org.json.JSONObject;

public final class RadioMenu extends Menu {
    private Table rows;
    private Label status, time, currentTitle, count;
    private Slider seek;
    private TextButton previousTrack, pause, nextTrack, repeatOne, shuffle, add;
    private PlayerGlyph pauseGlyph, shuffleGlyph, repeatGlyph;
    private com.badlogic.gdx.graphics.Texture iconPixel;
    private TextField link;
    private ScrollPane playlist;
    private int revision = Integer.MIN_VALUE;
    private String current = "";
    private boolean dragging;
    private float width;
    private final com.badlogic.gdx.utils.ObjectMap<String,Label> requestTimers=new com.badlogic.gdx.utils.ObjectMap<>();

    private Label label(String text, String style) { return new Label(text, BrainOutClient.Skin, style); }
    private Label label(String text) { return label(text,"title-small"); }
    private void send(String op) { HubRadio.command(new JSONObject().put("op",op)); }
    private TextButton button(String text, Runnable action) {
        TextButton button=new TextButton(text,BrainOutClient.Skin,"button-default");
        button.addListener(new ClickListener(){public void clicked(InputEvent e,float x,float y){
            if(button.isDisabled())return;
            Menu.playSound(MenuSound.select);action.run();
        }});
        return button;
    }
    private TextButton iconButton(String name,int kind,Runnable action){
        TextButton button=button("",action);button.setName(name);
        PlayerGlyph glyph=new PlayerGlyph(kind);glyph.setName("player-glyph");glyph.setFillParent(true);
        glyph.setTouchable(com.badlogic.gdx.scenes.scene2d.Touchable.disabled);button.addActor(glyph);
        return button;
    }
    // Native 2x2 pixel geometry, independent of the font and its supported symbols.
    private class PlayerGlyph extends Widget {
        private int kind;
        private boolean selected;
        private final String[] shuffleMask={
            "............#...",".............#..","##........#####.",
            "..##.....##..#..","...##...##..#...","....##.##.......",
            ".....###........","....##.##.......","...##...##..#...",
            "..##.....##..#..","##........#####.",".............#..","............#..."};
        PlayerGlyph(int kind){this.kind=kind;}
        private boolean pixel(int x,int y){
            if(kind==3)return shuffleMask[y].charAt(x)=='#';
            if(kind==1)return y>=2&&y<=10&&((x>=3&&x<=5)||(x>=9&&x<=11));
            if(kind==5)return (y==2&&x>=3&&x<=13)||(y==10&&x>=2&&x<=12)||
                (x==2&&y>=3&&y<=5)||(x==13&&y>=7&&y<=9)||
                (y<=4&&x==14-Math.abs(y-2))||(y>=8&&x==1+Math.abs(y-10))||
                (x==7&&y>=5&&y<=8)||(x==6&&y==6)||(y==8&&x>=6&&x<=8);
            if(kind==2||kind==4){int p=kind==4?14-x:x;return (p>=1&&p<=8&&Math.abs(y-6)<=8-p)||(p>=11&&p<=12&&y>=2&&y<=10);}
            return x>=3&&x<=11&&Math.abs(y-6)<=11-x;
        }
        @Override public void draw(com.badlogic.gdx.graphics.g2d.Batch batch,float parentAlpha){
            validate();
            if(iconPixel==null){
                com.badlogic.gdx.graphics.Pixmap p=new com.badlogic.gdx.graphics.Pixmap(1,1,com.badlogic.gdx.graphics.Pixmap.Format.RGBA8888);
                p.setColor(1,1,1,1);p.fill();iconPixel=new com.badlogic.gdx.graphics.Texture(p);p.dispose();
            }
            int columns=kind==3?16:15;
            float left=Math.round(getX()+(getWidth()-columns*2)/2),bottom=Math.round(getY()+(getHeight()-26)/2);
            float alpha=parentAlpha*getColor().a*(((TextButton)getParent()).isDisabled()?.3f:1f);
            float packed=batch.getPackedColor();
            for(int layer=0;layer<2;layer++){
                if(layer==0)batch.setColor(.48f,.45f,.57f,alpha);
                else if(selected)batch.setColor(1f,.83f,0f,alpha);
                else batch.setColor(1f,1f,.96f,alpha);
                for(int y=0;y<13;y++)for(int x=0;x<columns;x++)if(pixel(x,y))
                    batch.draw(iconPixel,left+x*2-(layer==0?2:0),bottom+(12-y)*2-(layer==0?2:0),2,2);
            }
            batch.setPackedColor(packed);
        }
    }
    @Override public void onRelease(){
        super.onRelease();
        if(iconPixel!=null){iconPixel.dispose();iconPixel=null;}
    }
    @Override public void onInit(){
        super.onInit();
        setScrollFocus(playlist);
    }
    public Table createUI() {
        revision=Integer.MIN_VALUE;current="";dragging=false;requestTimers.clear();
        previousTrack=pause=nextTrack=repeatOne=shuffle=null;
        width=Math.min(740,Gdx.graphics.getWidth()-48);
        Table box=new Table(BrainOutClient.Skin);box.setName("radio-window");
        box.setBackground("form-default");box.pad(16);
        Table header=new Table();
        header.add(label("РАДИО","title-yellow")).expandX().left();
        header.add(label(!HubRadio.isSynchronized()?"ЛИЧНЫЙ ПЛЕЙЛИСТ":HomeHub.OWNER?"ВАШ ЭФИР":"ЭФИР ХОЗЯИНА","title-gray")).right();
        box.add(header).width(width).height(32).padBottom(12).row();

        Table player=new Table(BrainOutClient.Skin);player.setBackground("form-gray");player.pad(12);
        player.add(label("СЕЙЧАС В ЭФИРЕ","title-level")).expandX().left();
        time=label("0:00 / 0:00");player.add(time).right().row();
        currentTitle=label("Выберите первый трек");currentTitle.setEllipsis(true);
        player.add(currentTitle).colspan(2).width(width-24).height(32).left().row();
        status=label("","title-gray");status.setEllipsis(true);
        player.add(status).colspan(2).width(width-24).height(24).left().row();
        seek=new Slider(0,1,1,false,BrainOutClient.Skin,"slider-default");seek.setDisabled(!HubRadio.canControl());
        player.add(seek).colspan(2).fillX().height(22).padBottom(8).row();
        if(HubRadio.canControl()) {
            Table controls=new Table();controls.defaults().height(44).padRight(8);
            previousTrack=iconButton("radio-previous",4,()->send("previous"));controls.add(previousTrack).width(56);
            pause=iconButton("radio-play-pause",0,()->send("pause"));
            pauseGlyph=(PlayerGlyph)pause.findActor("player-glyph");controls.add(pause).width(64);
            nextTrack=iconButton("radio-next",2,()->send("next"));controls.add(nextTrack).width(56);
            controls.add().expandX();
            repeatOne=iconButton("radio-repeat",5,()->send("repeat"));
            repeatGlyph=(PlayerGlyph)repeatOne.findActor("player-glyph");controls.add(repeatOne).width(56);
            shuffle=iconButton("radio-shuffle",3,()->send("shuffle"));
            shuffleGlyph=(PlayerGlyph)shuffle.findActor("player-glyph");controls.add(shuffle).width(56).padRight(0);
            player.add(controls).colspan(2).fillX().row();
        }
        box.add(player).width(width).padBottom(12).row();

        Table entry=new Table();
        entry.add(label(HubRadio.canControl()?"ДОБАВИТЬ ТРЕК":"ЗАПРОСИТЬ ТРЕК","title-level")).colspan(2).left().padBottom(6).row();
        link=new TextField("",BrainOutClient.Skin,"edit-default");link.setMessageText("Вставьте ссылку на YouTube");
        entry.add(link).expandX().fillX().height(36).padRight(8);
        add=button(HubRadio.canControl()?"Добавить":"Запросить",()->HubRadio.add(link.getText().trim()));
        entry.add(add).width(140).height(36);
        box.add(entry).width(width).padBottom(12).row();

        Table listHeader=new Table();listHeader.add(label("ОЧЕРЕДЬ","title-level")).expandX().left();
        count=label("0 треков","title-gray");listHeader.add(count).right();
        box.add(listHeader).width(width).height(26).row();
        rows=new Table(BrainOutClient.Skin);rows.top();
        playlist=new ScrollPane(rows,BrainOutClient.Skin,"scroll-default");
        playlist.setName("radio-playlist");
        playlist.setScrollingDisabled(true,false);playlist.setFadeScrollBars(false);
        box.add(playlist).width(width).height(4 * (72 + 4)).row();
        Table footer=new Table();
        if(!HomeHub.OWNER){
        TextButton sync=button("Синхронизация с хостом: "+(HubRadio.isSynchronized()?"ВКЛ":"ВЫКЛ"),()->{
            HubRadio.setSynchronized(!HubRadio.isSynchronized());reset();setScrollFocus(playlist);
        });
        sync.setName("radio-sync-host");
        footer.add(sync).height(36).padRight(12);
        }
        footer.add().expandX();
        footer.add(button("Закрыть",this::pop)).width(140).height(36);
        box.add(footer).width(width).padTop(8).row();
        return box;
    }
    public void act(float dt) {
        super.act(dt);if(rows==null)return;
        JSONObject state=HubRadio.state;JSONArray tracks=state.optJSONArray("queue");
        String selected=state.optString("current");JSONObject nowTrack=null;
        if(tracks!=null)for(int i=0;i<tracks.length();i++)if(tracks.getJSONObject(i).optString("id").equals(selected))nowTrack=tracks.getJSONObject(i);
        double duration=nowTrack==null?0:nowTrack.optDouble("duration",0);
        currentTitle.setText(nowTrack==null?"Выберите первый трек":nowTrack.optString("title"));
        status.setText(HubRadio.status);
        time.setText(format(dragging?seek.getValue():HubRadio.position())+" / "+format((float)duration));
        boolean now=seek.isDragging();
        if(dragging&&!now&&HubRadio.canControl())HubRadio.command(new JSONObject().put("op","seek").put("position",seek.getValue()));
        if(!now&&!dragging){seek.setRange(0,(float)Math.max(1,duration));seek.setValue(HubRadio.position());}
        dragging=now;seek.setDisabled(!HubRadio.canControl()||nowTrack==null);
        add.setDisabled(HubRadio.adding||link.getText().trim().isEmpty());
        add.setText(HubRadio.adding?"Проверка...":HubRadio.canControl()?"Добавить":"Запросить");
        if(pause!=null){pauseGlyph.kind=state.optBoolean("paused")?0:1;pause.setDisabled(nowTrack==null);nextTrack.setDisabled(nowTrack==null);previousTrack.setDisabled(nowTrack==null);}
        if(shuffle!=null)shuffleGlyph.selected=state.optBoolean("shuffle");
        if(repeatOne!=null)repeatGlyph.selected=state.optBoolean("repeat_one");
        JSONArray requests=state.optJSONArray("requests");
        updateRequestTimers(requests);
        int next=state.optInt("revision",-1);
        if(next==revision&&current.equals(selected))return;
        revision=next;current=selected;float scroll=playlist.getScrollY();rows.clear();requestTimers.clear();
        int waiting=requests==null?0:requests.length();
        int total=tracks==null?0:tracks.length();count.setText("Заявок: "+waiting+"  /  Треков: "+total);
        if(waiting>0){
            rows.add(label("ОЖИДАЮТ ПРИНЯТИЯ","title-small-item")).expandX().left().pad(8).row();
            for(int i=0;i<waiting;i++) addRequest(requests.getJSONObject(i));
            rows.add(label("ПЛЕЙЛИСТ","title-level")).left().pad(8).row();
        }
        if(total==0){
            Table empty=new Table(BrainOutClient.Skin);empty.setBackground("form-gray");
            empty.add(label("ЗДЕСЬ БУДЕТ ВАШ ПЛЕЙЛИСТ","title-gray")).padTop(24).padBottom(12).row();
            empty.add(label("Добавьте ссылку на YouTube выше")).padBottom(24);
            rows.add(empty).expandX().fillX();
        } else for(int i=0;i<total;i++){
            JSONObject track=tracks.getJSONObject(i);String id=track.getString("id");final int index=i;
            boolean selectedRow=id.equals(selected),request=!track.optString("requester").isEmpty();
            Table row=new Table(BrainOutClient.Skin);row.setBackground(selectedRow?"form-gray":"form-default");row.pad(8);row.setName("track-"+id);
            Label number=label(selectedRow?">":String.format("%02d",i+1),selectedRow?"title-level":"title-gray");
            row.add(number).width(32).left();
            Label name=label(track.optString("title"),selectedRow?"title-level":"title-small");name.setEllipsis(true);
            row.add(name).width(width-150).expandX().fillX().left();
            row.add(label(format((float)track.optDouble("duration")),"title-gray")).width(60).right().row();
            Table actions=new Table();
            Label attribution=label(request?"Заказал: "+requester(track):selectedRow?"В ЭФИРЕ":"ПЛЕЙЛИСТ",request?"title-small-item":"title-gray");
            attribution.setEllipsis(true);
            actions.add(attribution).width(HubRadio.canControl()?width-360:width-40).expandX().fillX().left();
            if(HubRadio.canControl()){
                TextButton play=button("Играть",()->HubRadio.command(new JSONObject().put("op","play").put("id",id)));
                actions.add(play).width(80).height(28).padLeft(6);
                TextButton up=button("Выше",()->HubRadio.command(new JSONObject().put("op","move").put("id",id).put("index",index-1)));up.setDisabled(i==0);
                actions.add(up).width(66).height(28).padLeft(4);
                TextButton down=button("Ниже",()->HubRadio.command(new JSONObject().put("op","move").put("id",id).put("index",index+1)));down.setDisabled(i==total-1);
                actions.add(down).width(66).height(28).padLeft(4);
                actions.add(button("Убрать",()->HubRadio.command(new JSONObject().put("op","remove").put("id",id)))).width(80).height(28).padLeft(4);
            }
            row.add(actions).colspan(3).fillX().padTop(6);
            rows.add(row).height(72).expandX().fillX().padBottom(4).row();
        }
        playlist.layout();playlist.setScrollY(scroll);
    }
    private String requester(JSONObject track){return track.optString("requester_name",track.optString("requester","Гость"));}
    private void addRequest(JSONObject track){
        String id=track.getString("id");
        Table row=new Table(BrainOutClient.Skin);row.setBackground("form-gray");row.pad(8);
        row.setName("request-"+id);
        Label title=label(track.optString("title"));title.setEllipsis(true);
        row.add(title).expandX().fillX().width(width-125).left();
        Label timer=label("","title-level");timer.setName("timer-"+id);requestTimers.put(id,timer);
        row.add(timer).width(90).right().row();
        Table actions=new Table();
        Label name=label("Заказал: "+requester(track),"title-small-item");name.setEllipsis(true);
        actions.add(name).width(width-240).expandX().fillX().left();
        if(HubRadio.canControl()){
            TextButton accept=button("Принять",()->HubRadio.command(new JSONObject().put("op","accept").put("id",id)));
            accept.setName("accept-"+id);actions.add(accept).width(100).height(30).padLeft(6);
            TextButton reject=button("Убрать",()->HubRadio.command(new JSONObject().put("op","remove").put("id",id)));
            reject.setName("reject-"+id);actions.add(reject).width(80).height(30).padLeft(6);
        }else actions.add(label("Ожидает решения","title-gray")).right();
        row.add(actions).colspan(2).fillX().padTop(6);
        rows.add(row).height(72).expandX().fillX().padBottom(4).row();
        timer.setText(format((float)Math.ceil(HubRadio.requestSecondsLeft(track))));
    }
    private void updateRequestTimers(JSONArray requests){
        if(requests==null)return;
        for(int i=0;i<requests.length();i++){
            JSONObject request=requests.getJSONObject(i);Label timer=requestTimers.get(request.optString("id"));
            if(timer!=null)timer.setText(format((float)Math.ceil(HubRadio.requestSecondsLeft(request))));
        }
    }
    private static String format(float value){int s=Math.max(0,(int)value);return(s/60)+":"+String.format("%02d",s%60);}
    public Object navigationKey(){return "hub-radio";}
    public boolean lockInput(){return true;}
    public boolean lockRender(){return true;}
    public boolean escape(){pop();return true;}
}
