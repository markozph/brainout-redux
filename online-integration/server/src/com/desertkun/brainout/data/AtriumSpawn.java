package com.desertkun.brainout.data;

import com.badlogic.gdx.math.Vector2;
import com.badlogic.gdx.utils.Array;
import com.desertkun.brainout.data.active.ActiveData;
import com.desertkun.brainout.data.active.PlayerData;
import com.desertkun.brainout.data.components.SubPointComponentData;
import java.util.WeakHashMap;

/** Distributed FFA respawns: distance, line of sight, live hazards and recent use. */
public final class AtriumSpawn {
    private static final WeakHashMap<ActiveData,Long> used=new WeakHashMap<>();
    public static SubPointComponentData choose(Map map,Array<SubPointComponentData> points,Array<PlayerData> enemies){
        Array<SubPointComponentData> candidates=new Array<>();
        float best=Float.MAX_VALUE;long now=System.nanoTime();
        for(SubPointComponentData point:points){
            ActiveData p=(ActiveData)point.getComponentObject();float score=0;
            Long at=used.get(p);if(at!=null)score+=Math.max(0,30-(now-at)/1e9f)*2;
            for(PlayerData enemy:enemies){
                if(!enemy.isAlive())continue;
                float d=Vector2.dst(p.getX(),p.getY(),enemy.getX(),enemy.getY());
                if(d<18)score+=(18-d)*40;
                if(p.isVisible(enemy))score+=1000f/(1+d/50);
            }
            for(ActiveData hazard:map.getActives().values()){
                String id=hazard.getContent()==null?"":hazard.getContent().getID();
                if(id.contains("grenade")||id.contains("molotov")||id.contains("explosive")){
                    float d=Vector2.dst(p.getX(),p.getY(),hazard.getX(),hazard.getY());
                    if(d<12)score+=(12-d)*100;
                }
            }
            if(score<best-1){best=score;candidates.clear();candidates.add(point);}
            else if(Math.abs(score-best)<=1)candidates.add(point);
        }
        SubPointComponentData chosen=candidates.random();used.put((ActiveData)chosen.getComponentObject(),now);return chosen;
    }
}
