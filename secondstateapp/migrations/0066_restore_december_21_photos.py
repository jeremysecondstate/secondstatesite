"""Fill missing December 21 covers from the three published auction catalogs."""

from datetime import datetime, timezone
import re

from django.db import migrations


ALD_LISTING = "https://aldfryslan.nl/veiling/sessie-vi-21-december-2026/"

# Each source ID maps to the lot number, stored UTC time, listing reference
# (Invaluable token or Ald Fryslân slug) and primary image within its catalog.
DURAN_PHOTOS = {
    "208015150": ("10", "17:00:00", "151c4e6842", "H0480-LHaZ9mT1O2zZMG.jpg"),
    "208015153": ("13", "17:00:00", "61f328dd10", "H0480-LjFq1vbdtImLFC.jpg"),
    "208015154": ("14", "17:00:00", "d79b3736f6", "H0480-LXDtyaDd4ILr45.jpg"),
    "208015158": ("18", "17:00:00", "b6d17bebb2", "H0480-LO2qc2E6YZ61Wj.jpg"),
    "208015160": ("20", "17:00:00", "feda7adea8", "H0480-LZmpKYTIlH5wnl.jpg"),
    "208015201": ("62", "17:00:00", "965a541651", "H0480-L1ssE1pqkHNXYk.jpg"),
    "208015208": ("69", "17:00:00", "d7899788b8", "H0480-L9pPPDPsJejiiG.jpg"),
    "208015219": ("80", "17:00:00", "d4ed9d3b05", "H0480-Lwnp6kCBBYU9dO.jpg"),
    "208015229": ("90", "17:00:00", "f7a56c3375", "H0480-Lu2tM8jORn40CT.jpg"),
    "208015230": ("91", "17:00:00", "e896d54827", "H0480-L49PlBryFVRT5f.jpg"),
    "208015231": ("92", "17:00:00", "9701f7905d", "H0480-LuQzEN6JzCIryU.jpg"),
    "208015252": ("113", "17:00:00", "1751d5dd8b", "H0480-LCpogoCmSs0LIu.jpg"),
    "208015253": ("114", "17:00:00", "e864f26e73", "H0480-Lt6660Gcpw7viX.jpg"),
    "208015265": ("126", "17:00:00", "df6a165ab3", "H0480-LI59gk8ewdyola.jpg"),
    "208015268": ("129", "17:00:00", "c982e01d5c", "H0480-LqVxRF6QScuMM1.jpg"),
    "208015282": ("143", "17:00:00", "f58ee43c26", "H0480-LFI2SBydr6ipqH.jpg"),
    "208015283": ("144", "17:00:00", "d2fad94d9f", "H0480-LpQ8PFr2ltoDmB.jpg"),
    "208015284": ("145", "17:00:00", "41698acda1", "H0480-LffP90L4zjgK6g.jpg"),
    "208015285": ("146", "17:00:00", "33719a1de1", "H0480-LWARu26mvN9OFJ.jpg"),
    "208015286": ("147", "17:00:00", "b3afc75bd6", "H0480-LWERJrZ5qaPfqa.jpg"),
    "208015287": ("148", "17:00:00", "daf9e430a4", "H0480-LAyeoTIxfLa13w.jpg"),
    "208015288": ("149", "17:00:00", "466112fac8", "H0480-Len1iN3T9tV97T.jpg"),
    "208015289": ("150", "17:00:00", "4ccda42e2e", "H0480-LvZUQoCbpPlc4z.jpg"),
    "208015317": ("178", "17:00:00", "19895492b1", "H0480-LTi2qJitSgxKwO.jpg"),
    "208015333": ("194", "17:00:00", "1eb98f263f", "H0480-L3iY71V32Fplmj.jpg"),
    "208015334": ("195", "17:00:00", "0cfa26315e", "H0480-LqLxAGH9zfNr6H.jpg"),
    "208015335": ("196", "17:00:00", "0ae4f0acba", "H0480-LOco3fEzsjfMaP.jpg"),
    "208015337": ("198", "17:00:00", "edbad992d9", "H0480-LhWAoS4KbPNVen.jpg"),
    "208015338": ("199", "17:00:00", "df6e74f340", "H0480-LvFjy7KBjGJtOz.jpg"),
    "208015340": ("201", "17:00:00", "c2f72ca71d", "H0480-LaeBKIhRiPcJ7z.jpg"),
    "208015349": ("210", "17:00:00", "50ba7ca78c", "H0480-L0qKqIPztr7Pwy.jpg"),
    "208015353": ("214", "17:00:00", "2013842162", "H0480-LVApQv38vAOZa0.jpg"),
    "208015356": ("217", "17:00:00", "6415fde288", "H0480-LghNNu2fTRLN0i.jpg"),
    "208015364": ("225", "17:00:00", "5252b23b90", "H0480-L1byivrmrtA8x5.jpg"),
    "208015380": ("241", "17:00:00", "2d809907ee", "H0480-L8Q0iRI0T9Uw0I.jpg"),
    "208015400": ("262", "17:00:00", "a688be2789", "H0480-LQ2kJLUsBilMET.jpg"),
    "208015401": ("263", "17:00:00", "79848d21d8", "H0480-LYkLKW9fcVSYNs.jpg"),
    "208015409": ("271", "17:00:00", "a2060a7aae", "H0480-L69Yvnk6jpB3fb.jpg"),
    "208015430": ("293", "17:00:00", "1e8e9328c1", "H0480-Lo5TbtmFAIgfRU.jpg"),
    "208015431": ("294", "17:00:00", "5357839694", "H0480-LkjhovikzXapto.jpg"),
    "208015438": ("301", "17:00:00", "d1081a901a", "H0480-LSuG60lUfzEWTH.jpg"),
    "208015441": ("304", "17:00:00", "34625a4b4b", "H0480-LGAsfuCfwWOKsP.jpg"),
    "208015459": ("322", "17:00:00", "55ca0bd8ee", "H0480-LtGyo0DYVrLoyu.jpg"),
    "208015460": ("323", "17:00:00", "29f36248cd", "H0480-Ltc4YAfr6MZ8Y7.jpg"),
    "208015470": ("333", "17:00:00", "d744820b68", "H0480-LJ59KfCyt3KGqG.jpg"),
    "208015471": ("334", "17:00:00", "81ceb248e2", "H0480-LEsQPkbhdHRPeQ.jpg"),
    "208015472": ("335", "17:00:00", "8817b35e78", "H0480-Lhp4Hlx31Hw42W.jpg"),
    "208015473": ("336", "17:00:00", "78803834cb", "H0480-L7p9eDscipgdPF.jpg"),
    "208015474": ("337", "17:00:00", "720de03311", "H0480-LLiQBqFbTDQvRN.jpg"),
    "208015475": ("338", "17:00:00", "4cd0f94ade", "H0480-L9Qw3h5RF4f8Z0.jpg"),
    "208015476": ("339", "17:00:00", "20024175b8", "H0480-LO7PpmRwNCFbbF.jpg"),
    "208015477": ("340", "17:00:00", "f68147c77b", "H0480-LeYHcmbopqeRHG.jpg"),
    "208015478": ("341", "17:00:00", "f6ff90d95b", "H0480-LarB4OndPz4mMh.jpg"),
    "208015487": ("350", "17:00:00", "8bb3b7a35f", "H0480-LlwURmlvpyu4sZ.jpg"),
    "208015493": ("356", "17:00:00", "7ec71cdf25", "H0480-LtoWvKlduAyqs1.jpg"),
    "208015495": ("358", "17:00:00", "637cd81fb9", "H0480-LqPwnikOh2jB2E.jpg"),
    "208015498": ("361", "17:00:00", "fb19a21c6e", "H0480-LSH7kWgUEHESVu.jpg"),
    "208015500": ("363", "17:00:00", "c830d85611", "H0480-LNgCw6T1v4zjkj.jpg"),
    "208015512": ("375", "17:00:00", "a034fee3fe", "H0480-L37JeaqFoqJNMl.jpg"),
    "208015513": ("376", "17:00:00", "ce411da481", "H0480-Lqa8Inrqwp6Rdv.jpg"),
    "208015514": ("377", "17:00:00", "6923cf938a", "H0480-LeP8Risg7WNwjX.jpg"),
    "208015515": ("378", "17:00:00", "64668b39ab", "H0480-L2gTnCrAFcoRiD.jpg"),
    "208015516": ("379", "17:00:00", "7df6d1c198", "H0480-LX8YMN2li6BfXu.jpg"),
    "208015518": ("381", "17:00:00", "c6cbd1b5dd", "H0480-LFZB9BqgjllAlK.jpg"),
    "208015519": ("382", "17:00:00", "444c8f70c0", "H0480-LKUnu1jMXO4SAa.jpg"),
    "208015520": ("383", "17:00:00", "05b91c0470", "H0480-LsgmKWLHDrjzNM.jpg"),
    "208015521": ("384", "17:00:00", "9ad577737a", "H0480-LP11intfzleL5J.jpg"),
    "208015527": ("390", "17:00:00", "d02d3aa78c", "H0480-LEaPj8cwKwMOY1.jpg"),
    "208015534": ("397", "17:00:00", "dbbb5b6d01", "H0480-Llcgy2unpo1eN8.jpg"),
    "208015540": ("403", "17:00:00", "2338542222", "H0480-Ljo5TtXC5Tf2XV.jpg"),
    "208015541": ("404", "17:00:00", "064999bbaf", "H0480-L1wmykcjQMDXst.jpg"),
    "208015547": ("410", "17:00:00", "6538a9dd0d", "H0480-LnlqO21iJ74zq5.jpg"),
    "208015548": ("411", "17:00:00", "f369fb31be", "H0480-L6WyVNjRVuPP5C.jpg"),
    "208015557": ("420", "17:00:00", "44ef440b3e", "H0480-LNxwvV1uztJrn0.jpg"),
}

DISTRICT_PHOTOS = {
    "208184225": ("3307", "23:10:45", "816431ae63", "H19179-LynEOvUVkakpah.jpg"),
    "208184338": ("3420", "23:39:00", "32794f27f7", "H19179-LiMWJ4jiysqCHl.jpg"),
}

ALD_PHOTOS = {
    "d0b1cab6-5b0d-44e4-bed8-abac2f0a5e25": (
        "2335", "18:30:00", "kees-van-bohemen-1928-1985-variatie-op-een-golfbreker-i-1982",
        "373567/fitted_20.jpg",
    ),
    "d9cb5502-dbce-4673-ad49-f8a261d1d534": (
        "2341", "18:32:00", "jan-wiegers-1893-1959-driesprong-met-figuren",
        "373605/fitted_34.jpg",
    ),
    "52fb7b84-0406-4506-ad2a-b29330984258": (
        "2344", "18:33:00", "jan-wiegers-1893-1959-landschap-bij-davos",
        "373614/fitted_35.jpg",
    ),
    "c0044c45-e057-48cf-9a27-0fffdb096e05": (
        "2349", "18:34:40", "jan-wiegers-1893-1959-bocht-in-het-reitdiep",
        "373637/fitted_37.jpg",
    ),
    "59a20cc5-02ed-4e57-af24-76c8b1d87c09": (
        "2352", "18:35:40", "jan-wiegers-1893-1959-zwitsers-berglandschap-3d5dee",
        "373645/fitted_44.jpg",
    ),
    "5aba42d0-5d32-47a9-9f84-dca65eaedf7c": (
        "2357", "18:37:20", "jan-wiegers-1893-1959-schaakspelers",
        "373664/fitted_48.jpg",
    ),
    "94526efb-dd54-49e8-a410-caac7beb7076": (
        "2362", "18:39:00", "kaart-groninga-dominium-frisiae-orientalis-18e-eeuw",
        "373675/fitted_72.jpg",
    ),
    "7dbdc3a9-d0ef-4869-8fff-7a5fad2ba9a4": (
        "2365", "18:40:00", "carel-nicolaas-storm-van-s-gravesande-1841-1924-zeehaven-bij-avond-en-brug-in-rotterdam",
        "373686/fitted_58.jpg",
    ),
    "5e9b370d-3f75-459f-b665-319209d271d6": (
        "2370", "18:41:40", "robbert-de-bakker-1942-portret-van-tsuguharu-foujita",
        "373706/fitted_63.jpg",
    ),
    "37538dfb-87ba-4c4f-8891-8a2c9493b4f3": (
        "2375", "18:43:20", "chris-lebeau-1878-1945-portret-van-een-oude-man-1927",
        "373732/fitted_66.jpg",
    ),
    "431d85cc-2a47-4620-82cb-86e641e16dd6": (
        "2388", "18:47:40", "anton-pieck-1895-1987-poortje-van-de-latijnsche-school",
        "373778/fitted_159.jpg",
    ),
    "5d73b0fa-e7a1-4d1d-9181-934651642ced": (
        "2416", "18:57:00", "enrique-castells-capurro-1913-1987-prent-op-papier-de-postkoets",
        "373878/fitted_357.jpg",
    ),
    "13b94e88-aeb7-4266-a8f9-d23d4331de92": (
        "2418", "18:57:40", "18e-eeuwse-kaart-van-friesland-pieter-van-der-aa",
        "373884/fitted_165.jpg",
    ),
    "83d2ad77-52c1-4292-bb5d-2d611e36adf4": (
        "2442", "19:05:40", "map-met-diverse-paperassen-over-oa-treinen-a0f5fb",
        "378434/fitted_2442-1.jpg",
    ),
    "8df45b94-ac6c-4136-baec-f11e11de3e8b": (
        "2445", "19:06:40", "hn-werkman-1882-1945-chassidische-legenden-map-met-tien-reproducties",
        "373978/fitted_453.jpg",
    ),
    "696c5271-c22a-4628-aa38-2ad3339fa5e9": (
        "2451", "19:08:40", "corneille-1922-2010-hommage-mozart-1988",
        "373991/fitted_461.jpg",
    ),
    "ac19c2a9-88e8-4f92-8980-a6ced86dde22": (
        "2452", "19:09:00", "map-met-diverse-paperassen-over-oa-treinen-b14f7d",
        "374009/fitted_367.jpg",
    ),
    "b5d061cb-b8e0-4ad8-b01c-c865b881fa16": (
        "2455", "19:10:00", "lucebert-1924-1994-a-monkey-in-every-home-1972",
        "374014/fitted_463.jpg",
    ),
    "0fa64226-eae7-4245-bd21-790e64261076": (
        "2462", "19:12:20", "ids-wiersma-1878-1965-ets-grachtje-in-franeker-1914",
        "374032/fitted_528.jpg",
    ),
    "32a76b26-3311-42ba-9602-39fd4a088c93": (
        "2467", "19:14:00", "lot-van-drie-grafiekwerken-waaronder-tjeerd-tuinstra-en-arie-de-boer-franeker",
        "374053/fitted_531.jpg",
    ),
    "d74672bd-8ff8-4775-916c-b189b6210524": (
        "2474", "19:16:20", "verzameling-foto-s-van-leonard-cohen",
        "374080/fitted_185.jpg",
    ),
    "2d88e5a3-5950-4f1b-af08-f80762f2ced8": (
        "2484", "19:19:40", "albert-dillens-1844-1915-geliefden-in-een-bootje",
        "374112/fitted_605.jpg",
    ),
    "49043f1f-bb8c-4b57-8985-9b17fe8dab7b": (
        "2489", "19:21:20", "watts-phillips-1825-1874-a-suggestion-for-the-ship-the-leviathan",
        "374132/fitted_630.jpg",
    ),
    "bc4e98e8-d43f-4d1b-b044-8d6ab54a1841": (
        "2493", "19:22:40", "henry-heerup-1907-1993-h-stende-bonde",
        "374148/fitted_631.jpg",
    ),
    "59194eb0-b55c-4aa2-aa1e-838c1cc93b37": (
        "2500", "19:25:00", "tjibbe-hooghiemstra-kunstmap-en-relatiegeschenk",
        "374173/fitted_658.jpg",
    ),
    "3e3b05f0-f115-4f0a-bc32-96515166dcc2": (
        "2501", "19:25:20", "johan-hemkes-1894-1988-ets-yn-t-wetterl-n",
        "374177/fitted_703.jpg",
    ),
    "e6cf79ad-3060-47f7-9d9b-7889f9a2662b": (
        "2532", "19:35:40", "hein-driessen-1932-2025-lithografie-rijnpromenade",
        "374316/fitted_903.jpg",
    ),
    "01f84f92-57f7-4d02-b8e2-c91df0d0add0": (
        "2567", "19:47:20", "handgekleurde-antieke-gravure-kleef-brabant-en-vlaanderen",
        "377342/fitted_1097.jpg",
    ),
    "a0b1680b-0d73-4146-aa11-00351e21055d": (
        "2578", "19:51:00", "jan-roos-1951-2026-hekwerk-2003",
        "374511/fitted_1111.jpg",
    ),
    "416a9341-a308-4c09-92ce-8f6a208db1e1": (
        "2580", "19:51:40", "japanse-kunst-5x-waaronder-twee-19e-eeuwse-houtdrukken",
        "374517/fitted_927.jpg",
    ),
    "acf1bc63-b146-4261-9b52-5e0fc1e945f2": (
        "2582", "19:52:20", "alfred-tennyson-en-gustave-dor-elaine-enid-en-ginevra-drie-delen",
        "374532/fitted_1047.jpg",
    ),
    "f77a6d9f-1264-4dcf-a534-2124a7bc7385": (
        "2594", "19:56:20", "riekele-prins-1905-1954-kerk-te-breede",
        "377368/fitted_1182.jpg",
    ),
    "8f2c2145-1a32-49f1-9636-277f1f2161c3": (
        "2614", "20:03:00", "anthonie-waterloo-1609-1690-drie-boslandschappen",
        "377392/fitted_1316.jpg",
    ),
    "46412047-0995-4983-b7d7-237cd7deb8e7": (
        "2623", "20:06:00", "karel-frederik-bendorp-1736-1814-naar-jan-bulthuis-stadhouderlijk-hof-te-leeuwarden-1793",
        "374710/fitted_1484.jpg",
    ),
    "c5bb43b0-f9fc-46b0-983f-41b98de12b12": (
        "2631", "20:08:40", "sjoerd-de-vries-1907-1987-gezicht-op-grou",
        "374737/fitted_1517.jpg",
    ),
    "e318d0b1-202b-44f3-80a5-92fd0f5c428d": (
        "2636", "20:10:20", "dirk-homberg-1885-1952-baden-en-wassen-in-de-rivier",
        "374764/fitted_1527.jpg",
    ),
    "176a0030-002c-44df-ad91-14016cc1a85f": (
        "2648", "20:14:20", "watanabe-seitei-1851-1918-druiventros",
        "374808/fitted_1547.jpg",
    ),
    "c78f0356-37f5-4f89-9250-2d59e7e69650": (
        "2652", "20:15:40", "piet-de-vries-1932-2003-lot-van-twee-kampen-en-wartena",
        "374824/fitted_1556.jpg",
    ),
    "257b724b-eaeb-4320-b392-5bd8c3296172": (
        "2656", "20:17:00", "jan-stroosma-1928-1983-wadwijd-i",
        "374847/fitted_1557.jpg",
    ),
    "2f6a2b9b-0d23-40aa-9a5f-e81a8bedef20": (
        "2685", "20:26:40", "zuid-amerikaanse-bloempot-en-icoon-20e-eeuw-2x",
        "374956/fitted_1768.jpg",
    ),
    "aab89bae-e614-4338-ba2e-93cb7842ceec": (
        "2690", "20:28:20", "storm-van-s-gravesande-stadsgezichten-4x",
        "374976/fitted_1796.jpg",
    ),
    "25dc3d84-efff-4fe7-a709-4d36b8e705ed": (
        "2696", "20:30:20", "antieke-kaart-van-sneek-braun-en-hogenberg-1575",
        "375012/fitted_2038.jpg",
    ),
    "1916a6c6-d82d-423a-bcb7-056b6c59a3a4": (
        "2704", "20:33:00", "lot-van-acht-houtsneden-uit-wendingen-oa-else-berg-en-nieuwenkamp",
        "377466/fitted_1866.jpg",
    ),
    "15cd547f-c634-4f78-aba3-7fd712ee02eb": (
        "2729", "20:41:20", "simon-fokke-1712-1784-en-hendrik-kobell-1751-1779-dijkbreuk-op-texel-1775",
        "375152/fitted_2039.jpg",
    ),
    "7f0e0c1e-8a6a-4471-b7eb-91d6b9367666": (
        "2733", "20:42:40", "storm-van-s-gravesande-zeilschepen-4x",
        "375169/fitted_1792.jpg",
    ),
    "1964edc4-9dc7-4d11-b0ad-f264e63df6c8": (
        "2743", "20:46:00", "siep-van-den-berg-1913-1998-map-met-drie-zeefdrukken-en-vier-gedichten-de-koepel-2002",
        "375217/fitted_2076.jpg",
    ),
    "c94387e5-10d7-4c9f-abdd-fdba42b7a04f": (
        "2749", "20:48:00", "twee-reclameaffiches-absolut-versace-fotos-herb-ritts-1997",
        "375245/fitted_2279.jpg",
    ),
    "a1be06d3-2092-4762-b5df-a4571ca8b51e": (
        "2752", "20:49:00", "jozef-isra-ls-1824-1911-het-oude-paar",
        "375254/fitted_2108.jpg",
    ),
    "e3f90546-fecf-4a18-918b-e62ab3c749d1": (
        "2762", "20:52:20", "abe-gerlsma-1909-2012-aquatint-drooggevallen-dotter",
        "375301/fitted_2216.jpg",
    ),
    "32d39acc-a2e2-4ede-ae21-16ec884bfc14": (
        "2782", "20:59:00", "teunn-nijkamp-1943-2018-a-dogs-life-1975",
        "375393/fitted_2282.jpg",
    ),
    "a9c8a814-eee6-47ca-b82f-79d85ce4d4f4": (
        "2786", "21:00:20", "abe-gerlsma-1919-2012-drooggevallen-botter",
        "375412/fitted_2316.jpg",
    ),
    "e87251aa-1c7f-46ac-9a44-425ad325d190": (
        "2790", "21:01:40", "lot-van-drie-kunstwerken-met-vlieland",
        "375440/fitted_2318.jpg",
    ),
    "455d9ce2-c950-4839-90d6-bc2a73763063": (
        "2809", "21:08:00", "johan-hemkes-1894-1988-ets-de-kr-sdobbe",
        "375564/fitted_2343.jpg",
    ),
    "9ffc3999-80b4-410f-b6ce-1b28d2945de3": (
        "2828", "21:14:20", "fon-klement-1930-2000-prima-vera-1988",
        "377535/fitted_2432.jpg",
    ),
    "78e83a5a-a9f9-450a-98ef-3e775568df53": (
        "2834", "21:16:20", "fon-klement-1930-2000-signification",
        "377540/fitted_2436.jpg",
    ),
    "80f20668-e216-4645-8f92-61f0167d1944": (
        "2847", "21:20:40", "anne-huitema-1941-gaasterland",
        "375742/fitted_2465.jpg",
    ),
    "5c7f44e1-1906-4efe-a8e6-3c9ee99ca50f": (
        "2861", "21:25:20", "antieke-bijbel-amsterdam-1748",
        "375804/fitted_2662.jpg",
    ),
    "6f291465-d87a-42ac-a826-76c782237726": (
        "2863", "21:26:00", "archibald-thorburn-1860-1935-the-glory-of-autumn",
        "375806/fitted_2601.jpg",
    ),
    "59e9d27d-d571-459d-81b4-c3776f668bbe": (
        "2874", "21:29:40", "anton-heyboer-1924-2005-het-symbool-vna-de-onschuld",
        "346298/fitted_1807_1.jpg",
    ),
    "8de6a225-f660-4d8f-a1c2-bb5045b9f7e6": (
        "2883", "21:32:40", "johannes-mulders-1899-1989-lot-van-zeven-werken-op-papier",
        "377567/fitted_2701.jpg",
    ),
    "2d9e5e17-da95-47c0-996a-6b8a1dec0137": (
        "2886", "21:33:40", "waalko-jans-dingemans-1873-1925-vier-etsen-oa-martinitoren-groningen",
        "377903/fitted_2706.jpg",
    ),
    "7d041652-55fc-4d12-8015-5637b3e01c44": (
        "2893", "21:36:00", "18e-eeuwse-schuttersbrief-burgerwacht-amsterdam-1757",
        "341503/fitted_653.jpg",
    ),
    "b5d87ec7-b357-4b06-b45a-0d89f244ed22": (
        "2909", "21:41:20", "bauke-weistra-1932-2013-blauwe-symfonie",
        "377940/fitted_2759.jpg",
    ),
    "8ef5cd0b-2545-4e30-8e55-2850c6a9cd7d": (
        "2914", "21:43:00", "ids-wiersma-1878-1965-nieuwendam",
        "377949/fitted_2763.jpg",
    ),
    "307d74e7-1f20-4f82-946b-ab1458052633": (
        "2917", "21:44:00", "map-met-divers-prentwerk-18e-20e-eeuws-oa-het-stoombootsspel",
        "377577/fitted_2692.jpg",
    ),
    "12862ce3-c0f2-46bf-9f79-413ef68247fd": (
        "2918", "21:44:20", "andries-van-der-sloot-1883-1955-poortje-martinikerk-franeker",
        "377950/fitted_2767.jpg",
    ),
    "ab69e49f-55a5-4e6b-bcc1-caf878ec7293": (
        "2922", "21:45:40", "georg-braun-1541-1622-en-frans-hogenberg-ca-1539-1590-stavoren",
        "377964/fitted_2771.jpg",
    ),
    "f7593f29-1378-4ad2-9916-2a9db8fe780a": (
        "2930", "21:48:20", "anton-heyboer-1924-2005-de-bloedrode-appel-1985",
        "350402/fitted_2630.jpg",
    ),
    "802917bb-e50a-4829-9d67-35bf730efc76": (
        "2957", "21:56:40", "fons-franken-1919-portret-van-een-siamese-kat-1975",
        "347696/fitted_2165.jpg",
    ),
}

CATALOGS = (
    (
        "Invaluable", "Fernando Duran", "https://www.invaluable.com/catalog/MGL0VQWSEP",
        "https://image.invaluable.com/housePhotos/Fernando/11/823911/", DURAN_PHOTOS,
    ),
    (
        "Invaluable", "District Auction", "https://www.invaluable.com/catalog/SRPY0GQKLZ",
        "https://image.invaluable.com/housePhotos/districtauction/59/824359/", DISTRICT_PHOTOS,
    ),
    (
        "Ald Fryslân", "Ald Fryslan", "https://aldfryslan.nl/agenda/december-2026",
        "https://bidvise-production.ams3.cdn.digitaloceanspaces.com/uploads/item_image/image/", ALD_PHOTOS,
    ),
)


def restore_photos(apps, schema_editor):
    alias = schema_editor.connection.alias
    lots = apps.get_model("secondstateapp", "AuctionWatchLot").objects.using(alias)
    for source, house, sale_url, base, photos in CATALOGS:
        candidates = lots.select_for_update().filter(
            source=source, source_lot_id__in=photos, auction_house=house, sale_url=sale_url,
            superseded_by__isnull=True, image_url="",
        ).order_by("pk")
        for lot in candidates:
            number, clock, reference, path = photos[lot.source_lot_id]
            expected = datetime.fromisoformat(f"2026-12-21T{clock}").replace(tzinfo=timezone.utc)
            if lot.lot_number != number or lot.event_at != expected:
                continue
            if source == "Invaluable":
                if not re.fullmatch(
                    rf"https://www\.invaluable\.com/auction-lot/[^/?#]+-{number}-c-{reference}/?", lot.lot_url
                ):
                    continue
            elif lot.lot_url != ALD_LISTING + reference:
                continue
            lot.image_url = base + path
            lot.save(using=alias, update_fields=["image_url"])


class Migration(migrations.Migration):
    dependencies = [("secondstateapp", "0065_calendar_tracked_artist")]
    # Rolling back code must never remove a photo or overwrite a later replacement.
    operations = [migrations.RunPython(restore_photos, migrations.RunPython.noop, atomic=True)]
