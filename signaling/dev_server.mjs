// Loopback-only test harness, never a production server.
import {createServer} from "node:http";
import {writeFileSync} from "node:fs";
import worker from "./worker.mjs";
import {env} from "./check_worker.mjs";
const server=createServer(async(req,res)=>{
 try {
  const chunks=[];let size=0;
  for await(const chunk of req){size+=chunk.length;if(size>70000){res.writeHead(413);res.end();return;}chunks.push(chunk);}
  const response=await worker.fetch(new Request("http://127.0.0.1"+req.url,{method:req.method,headers:req.headers,body:chunks.length?Buffer.concat(chunks):undefined}),env);
  res.writeHead(response.status,Object.fromEntries(response.headers));res.end(Buffer.from(await response.arrayBuffer()));
 } catch(e){res.writeHead(500);res.end("test server failed");}
});
server.listen(0,"127.0.0.1",()=>{writeFileSync(process.argv[2],String(server.address().port));console.log("LOCAL_SIGNALING_READY");});
