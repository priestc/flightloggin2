/*
 * Draws a FlightLoggin' KML map (routes and airports) on an OpenStreetMap
 * map with Leaflet. The page sets `kml_url` (the .kmz download) and
 * `map_icons` (style name -> icon URL); the KML itself is fetched with
 * ?format=kml so the browser doesn't have to unzip it.
 */
(function() {

    var TILE_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
    var ATTRIBUTION = '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';

    function text(parent, tag) {
        var el = parent.getElementsByTagName(tag)[0];
        return el ? el.textContent.trim() : '';
    }

    function escapeHtml(s) {
        return s.replace(/[&<>"']/g, function(c) {
            return {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c];
        });
    }

    // KML colors are aabbggrr
    function kmlColor(c) {
        c = (c || 'ff0000ff').toLowerCase();
        return {
            color: '#' + c.substr(6, 2) + c.substr(4, 2) + c.substr(2, 2),
            opacity: parseInt(c.substr(0, 2), 16) / 255
        };
    }

    function readStyles(doc) {
        var styles = {};
        var els = doc.getElementsByTagName('Style');
        for (var i = 0; i < els.length; i++) {
            var s = els[i], id = s.getAttribute('id'), line = s.getElementsByTagName('LineStyle')[0];
            if (line) {
                var c = kmlColor(text(line, 'color'));
                styles[id] = {color: c.color, opacity: c.opacity, weight: parseFloat(text(line, 'width')) || 2};
            }
            var href = text(s, 'href');  // files/yellow.png
            if (href) {
                var name = href.replace(/^.*\//, '').replace(/\.png$/, '');
                styles[id] = {icon: map_icons[name] || map_icons.white};
            }
        }
        return styles;
    }

    function coords(s) {
        var out = [];
        s.trim().split(/\s+/).forEach(function(p) {
            var xy = p.split(',');
            if (xy.length >= 2) out.push([parseFloat(xy[1]), parseFloat(xy[0])]);
        });
        return out;
    }

    // points along the great circle from a to b ([lat, lng], degrees)
    function greatCircle(a, b) {
        var rad = Math.PI / 180;
        var lat1 = a[0] * rad, lng1 = a[1] * rad, lat2 = b[0] * rad, lng2 = b[1] * rad;
        var d = 2 * Math.asin(Math.sqrt(Math.pow(Math.sin((lat1 - lat2) / 2), 2) +
                Math.cos(lat1) * Math.cos(lat2) * Math.pow(Math.sin((lng1 - lng2) / 2), 2)));
        var steps = Math.min(64, Math.ceil(d / (2 * rad)));  // one point every ~2 degrees
        if (steps < 2) return [a, b];
        var pts = [];
        for (var i = 0; i <= steps; i++) {
            var f = i / steps;
            var A = Math.sin((1 - f) * d) / Math.sin(d), B = Math.sin(f * d) / Math.sin(d);
            var x = A * Math.cos(lat1) * Math.cos(lng1) + B * Math.cos(lat2) * Math.cos(lng2);
            var y = A * Math.cos(lat1) * Math.sin(lng1) + B * Math.cos(lat2) * Math.sin(lng2);
            var z = A * Math.sin(lat1) + B * Math.sin(lat2);
            pts.push([Math.atan2(z, Math.sqrt(x * x + y * y)) / rad, Math.atan2(y, x) / rad]);
        }
        return pts;
    }

    function routeLine(points) {
        var out = [];
        for (var i = 0; i < points.length - 1; i++) {
            var seg = greatCircle(points[i], points[i + 1]);
            out = out.concat(i ? seg.slice(1) : seg);
        }
        if (points.length === 1) out = points;
        // keep longitudes continuous so lines crossing 180 degrees don't wrap the globe
        for (var j = 1; j < out.length; j++) {
            while (out[j][1] - out[j - 1][1] > 180) out[j][1] -= 360;
            while (out[j][1] - out[j - 1][1] < -180) out[j][1] += 360;
        }
        return out;
    }

    function placemarkLayer(pm, styles) {
        var style = styles[text(pm, 'styleUrl').replace(/^#/, '')] || {};
        var popup = '<b>' + escapeHtml(text(pm, 'name')) + '</b><br>' + text(pm, 'description');
        var point = pm.getElementsByTagName('Point')[0];
        var line = pm.getElementsByTagName('LineString')[0];
        var layer;
        if (point) {
            var ll = coords(text(point, 'coordinates'))[0];
            if (!ll) return null;
            layer = L.marker(ll, {
                title: text(pm, 'name'),
                icon: L.icon({iconUrl: style.icon || map_icons.white, iconSize: [20, 20], iconAnchor: [10, 10], popupAnchor: [0, -8]})
            });
        } else if (line) {
            var pts = coords(text(line, 'coordinates'));
            if (!pts.length) return null;
            layer = L.polyline(routeLine(pts), {
                color: style.color || '#d20014', opacity: style.opacity || 0.8, weight: style.weight || 2
            });
        } else {
            return null;
        }
        return layer.bindPopup(popup);
    }

    function draw(map, doc) {
        var styles = readStyles(doc), overlays = {}, all = L.featureGroup();
        var folders = doc.getElementsByTagName('Folder');
        for (var i = 0; i < folders.length; i++) {
            var group = L.featureGroup(), pms = folders[i].getElementsByTagName('Placemark');
            for (var j = 0; j < pms.length; j++) {
                var layer = placemarkLayer(pms[j], styles);
                if (layer) group.addLayer(layer);
            }
            if (!group.getLayers().length) continue;
            var name = escapeHtml(text(folders[i], 'name') || 'Layer ' + (i + 1));
            while (overlays[name]) name += ' ';
            overlays[name] = group;
            group.addTo(map);
            all.addLayer(group);
        }
        if (Object.keys(overlays).length > 1) {
            L.control.layers(null, overlays, {collapsed: true}).addTo(map);
        }
        if (all.getLayers().length) {
            map.fitBounds(all.getBounds(), {padding: [20, 20], maxZoom: 10});
        }
    }

    $(function() {
        var el = document.getElementById('gmap');
        if (!el || typeof kml_url === 'undefined') return;

        var map = L.map(el, {worldCopyJump: true}).setView([39.8, -98.6], 4);
        L.tileLayer(TILE_URL, {
            maxZoom: 18, attribution: ATTRIBUTION,
            // OSM's tile policy requires a Referer; the site's same-origin policy would send none
            referrerPolicy: 'strict-origin-when-cross-origin'
        }).addTo(map);

        $.ajax({url: kml_url, data: {format: 'kml'}, dataType: 'text'})
            .done(function(kml) {
                var doc = new DOMParser().parseFromString(kml, 'application/xml');
                if (!doc.getElementsByTagName('parsererror').length) draw(map, doc);
            });
    });

    $(function() {
        $('#toggle a').toggle(function() {
            $(this).text("Hide Map Key");
            $('#key').show('slow');
        }, function() {
            $(this).text("Show Map Key");
            $('#key').hide('slow');
        });
    });

})();
