package com.desertkun.brainout.server.http;

import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.util.concurrent.Executors;

public class ContentHttpServer
{
    private HttpServer server;
    private ReduxAdminHandler admin;

    public ContentHttpServer(int port) throws IOException
    {
        this.server = HttpServer.create(new InetSocketAddress(port), 0);

    }

    public void start()
    {
        admin = new ReduxAdminHandler();
        server.createContext("/redux-admin", admin);
        server.createContext("/map", new MapHandler());
        server.createContext("/map-dimensions", new MapDimensionHandler());
        server.createContext("/add-image", new AddImageExtensionHandler());
        server.createContext("/upload-map", new UploadMapHandler());

        server.setExecutor(Executors.newFixedThreadPool(4));

        server.start();
    }

    public void stop()
    {
        if (admin != null) admin.close();
        server.stop(0);
    }
}
