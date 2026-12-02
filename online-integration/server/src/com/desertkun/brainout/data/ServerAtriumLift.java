package com.desertkun.brainout.data;

import com.desertkun.brainout.BrainOutServer;
import com.desertkun.brainout.common.msg.server.ServerActiveMoveMsg;
import com.desertkun.brainout.data.active.ActiveData;
import java.util.IdentityHashMap;

/** One authoritative shared phase, including current position in late-join map snapshots. */
public final class ServerAtriumLift {
    private static final float[] STOPS={12,28,44,60,44,28};
    private static final IdentityHashMap<Map,float[]> states=new IdentityHashMap<>();
    public static void release(Map map){states.remove(map);}
    public static void update(Map map,float dt){
        if(!AtriumLift.enabled(map))return;
        ActiveData marker=map.getActiveData(1000);if(marker==null)return;
        float[] s=states.get(map);
        if(s==null){s=new float[]{0,3,0};states.put(map,s);}
        float target=STOPS[(int)s[0]];
        if(s[1]>0)s[1]-=dt;
        else {
            float delta=target-marker.getY();
            if(Math.abs(delta)<=dt*4){marker.setY(target);s[0]=(s[0]+1)%STOPS.length;s[1]=3;}
            else marker.setY(marker.getY()+Math.signum(delta)*dt*4);
        }
        s[2]-=dt;
        if(s[2]<=0){
            s[2]=.1f;
            BrainOutServer.Controller.getClients().sendTCP(new ServerActiveMoveMsg(1000,marker.getX(),marker.getY(),0,0,0,map.getDimension()));
        }
    }
}
