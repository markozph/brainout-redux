package com.desertkun.brainout.data;

import com.desertkun.brainout.data.active.ActiveData;
import com.desertkun.brainout.data.components.SimplePhysicsComponentData;
import com.desertkun.brainout.data.block.BlockData;
import java.util.WeakHashMap;
import java.util.IdentityHashMap;

/** Local collision surface for a replicated, map-scoped passenger lift. */
public final class AtriumLift {
    public static final float LEFT=61, RIGHT=67, HEIGHT=5;
    private static final IdentityHashMap<Map,Float> smooth=new IdentityHashMap<>();
    private static final WeakHashMap<SimplePhysicsComponentData,Float> last=new WeakHashMap<>();
    private AtriumLift(){}
    public static boolean enabled(Map map){return map!=null && "atrium".equals(map.getName()) && "1000".equals(map.getCustom("atrium-lift"));}
    public static float floor(Map map){
        ActiveData marker=map.getActiveData(1000);
        return smooth.containsKey(map)?smooth.get(map):marker==null?12:marker.getY();
    }
    public static void interpolate(Map map,float dt){
        if(!enabled(map))return;
        ActiveData marker=map.getActiveData(1000);if(marker==null)return;
        float target=marker.getY(),old=floor(map);
        smooth.put(map,Math.abs(target-old)>6?target:old+(target-old)*Math.min(1,dt*18));
    }
    public static void release(Map map){smooth.remove(map);}
    public static void before(SimplePhysicsComponentData phy){
        Map map=phy.getActiveData().getMap();if(!enabled(map))return;
        step(phy,map);
        float y=floor(map),previous=last.containsKey(phy)?last.get(phy):y;
        float feet=phy.getY()-phy.getHalfSize().y;
        if(phy.getX()>LEFT && phy.getX()<RIGHT && phy.getSpeed().y<=.2f && (Math.abs(feet-previous)<.22f || Math.abs(feet-previous-HEIGHT)<.22f) && Math.abs(y-previous)<1)
            phy.setY(phy.getY()+y-previous);
        last.put(phy,y);
    }
    private static void step(SimplePhysicsComponentData phy,Map map){
        if(!phy.hasContact(SimplePhysicsComponentData.Contact.bottom)||phy.getSpeed().y>.2f||Math.abs(phy.getSpeed().x)<.1f)return;
        float feet=phy.getY()-phy.getHalfSize().y;
        float edge=phy.getX()+Math.signum(phy.getSpeed().x)*(phy.getHalfSize().x+.12f);
        BlockData obstacle=map.getBlockAt(edge,feet+.1f,1);
        if(obstacle==null||obstacle.isFixture())return;
        float raise=(float)Math.floor(feet+.1f)+1-feet;
        if(raise<.05f||raise>1.1f)return;
        for(float xx=phy.getX()-phy.getHalfSize().x+.05f;xx<=phy.getX()+phy.getHalfSize().x+.15f;xx+=.4f)
            for(float yy=feet+raise+.05f;yy<feet+raise+phy.getSize().y;yy+=.4f){
                BlockData b=map.getBlockAt(xx,yy,1);
                if(b!=null&&!b.isFixture()&&!"platform".equals(b.getContent().getID()))return;
            }
        phy.setY(phy.getY()+raise+.01f);
    }
    public static void after(SimplePhysicsComponentData phy,float previousFeet){
        Map map=phy.getActiveData().getMap();if(!enabled(map))return;
        if(phy.getX()+phy.getHalfSize().x<=LEFT || phy.getX()-phy.getHalfSize().x>=RIGHT)return;
        float y=floor(map),feet=phy.getY()-phy.getHalfSize().y;
        float head=phy.getY()+phy.getHalfSize().y;
        if(phy.getSpeed().y>0 && previousFeet+phy.getSize().y<=y+4.6f && head>=y+4.6f){
            phy.setY(y+4.6f-phy.getHalfSize().y-.01f);phy.getSpeed().y=0;
        }
        for(int level=1;level>=0;level--){
            float surface=y+level*HEIGHT;
            if(phy.getSpeed().y<=.2f && previousFeet>=surface-.25f && feet<=surface+.04f){
                phy.setY(surface+phy.getHalfSize().y+.01f);phy.getSpeed().y=0;
                BlockData support=map.getBlock(8,7,1);
                if(support!=null)phy.getContact(SimplePhysicsComponentData.Contact.bottom).set(support,61,(int)surface-1);
                return;
            }
        }
    }
}
