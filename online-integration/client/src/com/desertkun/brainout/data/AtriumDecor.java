package com.desertkun.brainout.data;

import com.badlogic.gdx.graphics.Texture;
import com.badlogic.gdx.graphics.Pixmap;
import com.badlogic.gdx.graphics.g2d.Batch;
import com.badlogic.gdx.graphics.g2d.BitmapFont;
import com.badlogic.gdx.graphics.g2d.GlyphLayout;
import com.badlogic.gdx.scenes.scene2d.ui.Label;
import com.desertkun.brainout.BrainOutClient;
import com.desertkun.brainout.data.interfaces.Renderable;
import com.desertkun.brainout.data.interfaces.RenderContext;

/** Pixel-grid architectural details and original game font, no high-resolution overlays. */
public final class AtriumDecor implements Renderable {
    private final Map map;
    private Texture pixel;
    public AtriumDecor(Map map){this.map=map;}
    private void box(Batch b,float x,float y,float w,float h,float r,float g,float blue){
        b.setColor(r,g,blue,1);b.draw(pixel,x,y,w,h);
    }
    private void sign(Batch b,float x,float y,float width,String text){
        box(b,x,y,width,2.1f,.19f,.24f,.24f);
        box(b,x+.125f,y+.125f,width-.25f,1.85f,.62f,.60f,.48f);
        BitmapFont font=BrainOutClient.Skin.get("title-small",Label.LabelStyle.class).font;
        float sx=font.getData().scaleX,sy=font.getData().scaleY;
        com.badlogic.gdx.graphics.Color color=new com.badlogic.gdx.graphics.Color(font.getColor());
        try {
            font.getData().setScale(.0625f);font.setColor(.19f,.24f,.23f,1);
            GlyphLayout layout=new GlyphLayout(font,text);
            font.draw(b,text,Math.round((x+(width-layout.width)/2)*16)/16f,Math.round((y+1.6f)*16)/16f);
        } finally {font.getData().setScale(sx,sy);font.setColor(color);}
    }
    public void render(Batch b,RenderContext c){
        if(!AtriumLift.enabled(map))return;
        if(pixel==null){Pixmap p=new Pixmap(1,1,Pixmap.Format.RGBA8888);p.setColor(1,1,1,1);p.fill();pixel=new Texture(p);p.dispose();}
        float packed=b.getPackedColor();
        try {
            // Rear atrium facade: opaque-looking scenery does not create invisible collision.
            box(b,52,12,24,64,.18f,.22f,.23f);
            for(int f=12;f<=60;f+=16){
                for(int x:new int[]{53,69}){
                    box(b,x,f+5,5,8,.27f,.32f,.31f);
                    for(int col=0;col<2;col++)for(int row=0;row<3;row++)
                        box(b,x+.25f+col*2.35f,f+5.25f+row*2.5f,2.1f,2.2f,.34f,.41f,.42f);
                }
                box(b,52,f+14,24,.25f,.37f,.37f,.33f);
            }
            String[][] signs={{"АПТЕКА","ЗАКУСОЧНАЯ"},{"ОДЕЖДА","ЭЛЕКТРОНИКА"},{"КНИГИ","ИГРОВОЙ ЗАЛ"},{"КИНОТЕАТР","КАФЕ"}};
            for(int i=0;i<4;i++){
                float f=12+i*16;
                sign(b,22,f+10.2f,11,signs[i][0]);sign(b,79,f+10.2f,14,signs[i][1]);
                for(int x:new int[]{23,40,79,98}){
                    // Display shelving, alternating stock silhouettes and visible room trim.
                    box(b,x,f+.15f,3.8f,3.6f,.18f,.21f,.22f);
                    for(int shelf=0;shelf<3;shelf++){
                        box(b,x,f+.4f+shelf,3.8f,.125f,.48f,.44f,.34f);
                        for(int item=0;item<6;item++)box(b,x+.2f+item*.55f,f+.55f+shelf,.3f,.6f,
                            .3f+(item%3)*.1f,.38f+(i%2)*.07f,.35f+(item%2)*.1f);
                    }
                }
                for(int x:new int[]{51,67}){
                    box(b,x,f+.15f,8.5f,.2f,.25f,.40f,.38f);
                    for(int post=0;post<5;post++)box(b,x+post*2,f,.125f,1.5f,.29f,.42f,.38f);
                    box(b,x,f+1.5f,8.5f,.125f,.39f,.53f,.47f);
                }
            }
            // Shaft rails and storey landing indicators never occupy the lift sweep.
            for(int x:new int[]{60,67}){
                box(b,x,8,.1875f,65,.27f,.29f,.29f);
                for(int y=12;y<=60;y+=16)box(b,x-.25f,y+2,.5f,.25f,.87f,.67f,.25f);
            }
            float y=AtriumLift.floor(map);
            box(b,61,y-.3f,6,.3f,.31f,.34f,.33f);
            box(b,61,y-.0625f,6,.0625f,.85f,.66f,.27f);
            box(b,61,y+4.6f,6,.35f,.31f,.34f,.33f);
            // Rear glass and narrow posts leave both side thresholds visibly open.
            box(b,61.25f,y+.2f,5.5f,4.2f,.20f,.30f,.31f);
            for(int x=62;x<=66;x+=2)box(b,x,y+.2f,.125f,4.2f,.48f,.55f,.52f);
            box(b,61.25f,y+2,5.5f,.125f,.50f,.53f,.46f);
            box(b,62,y+4.3f,4,.125f,.96f,.86f,.55f);
            box(b,61.3f,y+.15f,.1875f,4.3f,.40f,.45f,.42f);
            box(b,66.5f,y+.15f,.1875f,4.3f,.40f,.45f,.42f);
            // Rooftop skylight fragments sit only over wing ledges, center is open.
            for(int i=0;i<5;i++){
                box(b,45+i,77+i*.5f,1,.125f,.40f,.54f,.53f);
                box(b,78+i,79-i*.5f,1,.125f,.40f,.54f,.53f);
            }
        }finally{b.setPackedColor(packed);}
    }
    public void dispose(){if(pixel!=null){pixel.dispose();pixel=null;}}
    public boolean hasRender(){return true;}
    public int getLayer(){return 0;}
    public int getZIndex(){return 0;}
}
