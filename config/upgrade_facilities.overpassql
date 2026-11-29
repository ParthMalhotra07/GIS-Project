[out:json][timeout:60];
(
  nwr["amenity"~"^(school|college|university|hospital|clinic|bus_station)$"](12.64,77.54,12.96,77.86);
  nwr["highway"="bus_stop"](12.64,77.54,12.96,77.86);
  nwr["public_transport"~"^(platform|stop_position)$"]["bus"="yes"](12.64,77.54,12.96,77.86);
);
out geom;
