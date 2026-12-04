# ha-instant-pot
Home Assistant integration for new Wi-Fi Instant Pots and all other smart appliances that use the "Instant Connect" app by Instant Pot Brands. The integration does not send your data anywhere other than to Instant Brands' servers. 

![Screenshot from Home Assistant for Instant pot Pro](/Screenshot_HA.png?raw=true "Screenshot")


To install it, go to HACS in Home Assistant, click the three dots > Custom Integration, and paste the link to this repository. 

## Add cook time to a running cook

The action `instant_connect.add_cook_time` (`minutes`, 1 to 120, and `device_id` if you have
more than one pot) adds minutes to what the pot is cooking now, read from its live feed. It
sends Instant's `kitchenos:Command:Update` with the new cook time alone, as
[seanlaidlaw](https://github.com/seanlaidlaw/homeassistant-instantpot)'s and
[cchip201](https://github.com/cchip201/homeassistant-instantpot)'s forks do. With nothing
cooking it says so and sends nothing.
