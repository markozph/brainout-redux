package com.desertkun.brainout.menu.impl;

import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.client.states.CSGame;
import com.desertkun.brainout.data.Map;
import com.desertkun.brainout.data.active.ActiveData;
import com.desertkun.brainout.data.active.PlayerData;

/** Listener is the player, never the camera. The radio occupies the former workbench. */
public final class HubRadioSpatial {
    // Radio to the upper-right interior corner of lobby/bunker is about 56 world units.
    private static final float HALF_VOLUME_DISTANCE = 56f;
    private static float gain, pan;
    private HubRadioSpatial() {}
    public static float attenuation(float distance) {
        float d=Math.max(0,distance)/HALF_VOLUME_DISTANCE;
        return 1f/(1f+d*d);
    }
    public static float stereoPan(float sourceX,float listenerX) {
        return Math.max(-.9f,Math.min(.9f,(sourceX-listenerX)/24f));
    }
    public static void update() {
        gain=0;pan=0;
        if(BrainOutClient.ClientController==null)return;
        CSGame game=BrainOutClient.ClientController.getState(CSGame.class);
        PlayerData player=game==null?null:game.getPlayerData();
        if(player==null||!"bunker".equals(player.getDimension()))return;
        Map room=player.getMap();
        if(room==null||!"lobby".equals(room.getName()))return;
        for(ActiveData source:room.getActives().values()) {
            if(source.getContent()!=null&&"active-menu-workbench".equals(source.getContent().getID())) {
                gain=attenuation(com.badlogic.gdx.math.Vector2.dst(player.getX(),player.getY(),source.getX(),source.getY()));
                pan=stereoPan(source.getX(),player.getX());
                return;
            }
        }
    }
    public static float gain(){return gain;}
    public static float pan(){return pan;}
}
