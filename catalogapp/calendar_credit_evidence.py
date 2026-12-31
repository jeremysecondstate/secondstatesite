"""Auction credits identified by the specific work or edition.

Each tuple binds the provider, exact imported credit, and identified artist to
individual source records. A missing or revised credit cannot match by ID alone.
"""

# Source lot IDs can be opened at https://drouot.com/en/l/<id>.
SHORT_CREDITS = (
    # Kaminski 295. Green Shirt, 187/200, 28 x 40 in. The photograph
    # matches the lithograph and shows '85 despite the description's 1983.
    # https://www.invaluable.com/auction-lot/walesse-ting-woman-with-green-shirt-295-c-90e63b1aaa
    # https://image.invaluable.com/housePhotos/Kaminski/61/824861/H0109-LeCGYEI5TGt6GC.jpg
    # https://www.myartbroker.com/artist-walasse-ting/artwork-green-shirt-signed-print
    ("Invaluable", "Walesse Ting", "Walasse Ting", ("208372105",)),
    # Rossini 865. The Art Unlimited offset poster reproduces Ting's
    # 採花大盜 seal below the women and parrot, beneath the TING heading.
    # https://drouot.com/en/l/36646038-wallace-ting-offset-print-60x40-cm-minor-scratches-and-scuffs
    # https://www.tfam.museum/Exhibition/Exhibition_page.aspx?ddlLang=zh-tw&id=395
    ("Drouot", "Wallace TING", "Walasse Ting", ("36646038",)),
    # Rhoswens 505, Job en prière (Mourlot 253), 543, Couple noir au musicien
    # (Mourlot 296), and 550, a collage including Création and Paradise II.
    # https://cdn.drouot.com/d/lot/ftall/3136/189179/2982b385980ecf2986a59b648d298c59
    # https://www.maisonbibelot.com/it/asta-0310/marc-chagall-la-preghiera-di-giobbe-1960-171923
    # https://www.bidsquare.com/online-auctions/rhoswens/chagall---framed-print-10219699
    # https://fundacionbarrie.org/exposicion-marc-chagall
    # https://www.bidsquare.com/online-auctions/rhoswens/chagall---framed-collage-of-eight-prints-10219706
    # https://www.ncag-art-gallery.com/for-sale-art/marc-chagall-creation-1960/
    ("Drouot", "After Chagall", "Marc Chagall", ("36316580", "36316618", "36316625")),
    # Rhoswens 508. The group of nudes and date 26.6.60 match Personnages nus.
    # https://www.bidsquare.com/online-auctions/rhoswens/picasso---print-10219664
    # https://www.christies.com/lot/pablo-picasso-1881-1973-personnages-nus-193551/
    # Rhoswens 527. The left reproduction shows Picasso's Picador et femmes,
    # dated 10.6.60 and numbered III. These are reproductions, not the drawings.
    # https://www.bidsquare.com/online-auctions/rhoswens/picasso---framed-collage-of-two-prints-10219683
    # https://cep.museepicassoparis.fr/explorer/dessin-au-lavis-picador-et-femmes-10-juin-1960-apph10929
    # L'Huillier 61, Nymphes. The photograph shows Picasso's Danses (Bloch 750),
    # dated 13.2.54. The dimensions differ from the Koller impression.
    # https://www.interencheres.com/art-decoration/vente-classique-en-live-697258/lot-90554744.html
    # https://kollerauktionen.auctioneersvault.com/catalogues/a181h/files/assets/common/downloads/Koller%20Grafik%20%26%20Multiples%20Auktion%20Samstag%2C%201.%20Juli%202017%2C%2016.00%20Uhr.pdf#page=32
    ("Drouot", "After Picasso", "Pablo Picasso", ("36316583", "36316602", "36562988")),
    # Rhoswens 544, reproduction of page 46 from Tzara's Parler seul.
    # https://www.bidsquare.com/online-auctions/rhoswens/miro---framed-collage-of-prints-10219700
    # https://www.moma.org/collection/works/28943
    ("Drouot", "After Miro", "Joan Miró", ("36316619",)),
    # Magna Art Auctions 189887, lots 1100, 1166 and 1186. Philadelphia 1898 – New York 1976.
    # https://drouot.com/en/l/36520527-calder-philadelphia-1898-new-york-1976-the-waves-lithograph
    # https://www.phillips.com/detail/alexander-calder/174329
    # https://www.andrewjonesauctions.com/auction-lot/alexander-calder-american-1898-1976-derriere_6c4412da5d
    ("Drouot", "CALDER", "Alexander Calder", ("36520527", "36520593", "36520613")),
    # Magna 1052, 1075 and 1088 give Málaga 1881 – Mougins 1973.
    # https://drouot.com/en/l/36520479-picasso-malaga-1881-mougins-1973-le-peintre-masque-et-son
    ("Drouot", "PICASSO", "Pablo Picasso", ("36520479", "36520502", "36520515")),
    # Mytika 161, Verve VIII, 29–30. https://www.christies.com/en/lot/lot-6091705
    ("Drouot", "Picasso", "Pablo Picasso", ("36466743",)),
    # Aponem 150, Colombe de la Paix, dated 28.12.1961. Keep the After qualification.
    # https://www.gazette-drouot.com/lots/36380605--d-apres-picasso-edition---
    ("Drouot", "(D'après) PICASSO", "Pablo Picasso", ("36508641",)),
    # Alpilles Camargue 68, reproductions of the 1948–58 Vallauris exhibition posters.
    # https://www.vallaurisgolfejuan-tourisme.fr/wp-content/uploads/2018/10/depliant-A.V.E.C.pdf
    ("Drouot", "After PICASSO", "Pablo Picasso", ("36565751",)),

    # The Red Finch Auctions 190158. These references identify the credits
    # for the described illustrations, including reproductions and later printings.
    # https://www.liveauctioneers.com/catalog/442465_rare-illustrated-books-and-fine-prints/
    # 197, Autobiographie, Maeght, 1972, three double-page lithographs.
    # https://www.marcilhacexpert.com/expert_data/upload/files/catabrissonneau_20190405_bd.pdf#page=7
    ("Drouot", "Calder", "Alexander Calder", ("36570746",)),
    # 2 Bouquet de rêves, 18 Lettre dite du Voyant, 39 XXe Siècle, 101/102/226 La Mélodie acide,
    # 154 Cartones, 270 Sculptures, 275 Maravillas.
    # https://www.christies.com/en/lot/lot-4502646 · https://catalogue.bnf.fr/ark:/12148/cb34553031t
    # https://www.clevelandart.org/art/2011.186 · https://www.christies.com/en/lot/lot-4879100
    # https://emuseum.toledomuseum.org/objects/44394/miro-cartones-19591965
    # https://open.cr/spa/object_viewdetail?objectID=5280 · https://www.christies.com/en/lot/lot-5428205
    ("Drouot", "Miro", "Joan Miró", (
        "36570555", "36570571", "36570592", "36570653", "36570706", "36570775", "36570819", "36570824",
    )),
    ("Drouot", "Miró", "Joan Miró", ("36570654",)),
    # 9 Choix de pages, 31 Ulysses, 75 Lettres à Lou, 100 Visages, 225 Duthuit deluxe with
    # Nu allongé (Duthuit 125), 227 Dessins, thèmes et variations.
    # https://www.phillips.com/detail/%E4%BA%A8%E5%88%A9%C2%B7%E9%A6%AC%E8%92%82%E6%96%AF/152707 · https://www.moma.org/collection/works/28292
    # https://www.artcurial.com/ventes/2012/lots/383-a · https://www.nga.gov/artworks/165856-visages
    # https://www.liveauctioneers.com/item/250531745_matisse-dutuit-oeuvre-grave-2-vols-deluxe-edition-with-etching-reston-va
    # https://www.christies.com/en/lot/lot-1100577
    ("Drouot", "Matisse", "Henri Matisse", (
        "36570562", "36570584", "36570628", "36570652", "36570774", "36570776",
    )),
    # 29 Chagall Lithographe II and 162 Derrière le Miroir 225.
    # https://www.christies.com/en/lot/lot-6145958 · https://www.mchampetier.com/Maeght%20issue-Marc-Chagall-130694-work.html
    ("Drouot", "Chagall", "Marc Chagall", ("36570582", "36570714")),
    # 52, Lafond's illustrated Degas, 1918–19. https://drouot.com/en/l/36570605-degas-by-lafond-volumes-i-ii-henri-floury-paris-1918-paul
    ("Drouot", "After Degas", "Edgar Degas", ("36570605",)),
    # 76 L'Âge de Soleil, 115 VIIIe Pythique, 118 Corps perdu, 186 Le Siège de Jérusalem,
    # 255 Témoignage (the nude etching), 273 La Guerre et la Paix.
    # https://spencerart.ku.edu/art/collections-online/object/17557 · https://www.christies.com/en/lot/lot-6251351
    # https://www.moma.org/collection/works/29823 · https://cep.museepicassoparis.fr/explorer/le-siege-de-jerusalem-mp1992-9
    # https://www.moma.org/collection/works/30003 · https://www.moma.org/collection/works/29902
    ("Drouot", "Picasso", "Pablo Picasso", (
        "36570629", "36570667", "36570670", "36570736", "36570804", "36570822",
    )),
    # 97, La Ville, Tériade 1959, posthumous. https://www.christies.com/lot/lot-267515
    ("Drouot", "Leger", "Fernand Léger", ("36570649",)),
    # 109, La Nuit et le moment, 25 etchings. https://www.gazette-drouot.com/lots/2648783-crebillon-la-nuit-et-le-moment----
    ("Drouot", "Icart", "Louis Icart", ("36570661",)),
    # 214 Peintre du nu (1923) and 232 Renoir et ses amis (Delteil 8).
    # https://www.dominicwinter.co.uk/Auction/Lot/332-renoir-pierre-auguste-1841-1919-jeunes-filles-fleurissant-leurs-chapeaux-1921-etching/?lot=408051
    ("Drouot", "Renoir", "Auguste Renoir", ("36570763", "36570781")),
    # 259, individual etching from Nach dem Surrealismus (1972). https://www.grisebach.com/en/object-archive/4055047
    ("Drouot", "Dali", "Salvador Dalí", ("36570808",)),
    # 277, Le Moteur blanc, Du Bouchet, GLM 1956. https://www.christies.com/lot/lot-6304714
    ("Drouot", "Giacometti", "Alberto Giacometti", ("36570826",)),
)

# These credits qualify through a named contributor. Keep the full credit on
# the card so group members and qualifications are never replaced by one name.
_QUALIFIED_CREDITS = (
    # Sworders 78 and 79, Lamp and Kuan Ware and Arita Flask – Black, White Ware, 1990.
    # https://www.sworder.co.uk/auction/search/?au=1384
    # https://www.ngv.vic.gov.au/explore/collection/artist/3980/
    ("Invaluable", "Patrick Caulfield RA", "Patrick Caulfield", ("208204938", "208204939")),
    # Auction Partners 3444 and 3450, Lustmord in der Ackerstraße and Grimmiger Mann.
    # The catalog spells the artist's name Georges and identifies Ecce Homo, Malik, 1923.
    # https://www.moma.org/collection/works/illustratedbooks/26538
    ("Drouot", "Georges Grosz", "George Grosz", ("36639613", "36639619")),
    # Lots Road 1240 credits two 1958 pochoirs to Matisse and one from
    # 1956 to Picasso. Keep both names and omit a single-artist link.
    # https://drouot.com/en/l/36627657-a-set-of-three-pochoir-in-antique-velvet-frames-two-nudes-by
    ("Drouot", "MATISSE & PICASSO", "Henri Matisse", ("36627657",)),
    # Rhoswens 536, print after Chagall. The first photograph shows the name
    # Chagall Marc in white at lower left. This identifies the referenced artist only.
    # https://www.bidsquare.com/online-auctions/rhoswens/chagall---framed-print-10219692
    # https://s1.img.bidsquare.com/item/xl/4068/40686232.jpeg?t=1Xy56k
    ("Drouot", "After Chagall", "Marc Chagall", ("36316611",)),
    # Minerve 29–31, three posters for Invader's 2022–23 MIMA Rubikcubist exhibition.
    # https://www.mimamuseum.eu/invader-rubikcubist/
    ("Drouot", "SPACE INVADER", "Invader", ("36629990", "36629991", "36629992")),
    # Akiba 440, Pulp Fiction 117/150. The house identifies the composition as
    # after Banksy and transcribes the inscription as Bansky. Keep both facts.
    # https://www.invaluable.com/auction-lot/after-banksy-british-b-1974-pulp-fiction-print-on-paper-440-c-65b9e63219
    ("Invaluable", "After Bansky, P.O.W. Printmaking", "Banksy", ("208269066",)),
    # Yellow Peacock 80, a 20th-century print after Piranesi's Imaginary Prisons.
    # https://drouot.com/en/l/36566601-piranese-after-20th-century-plate-from-imaginary-prisons
    # https://www.metmuseum.org/art/collection/search/362795
    ("Drouot", "PIRANESE, D'après - XXe SIECLE", "Giovanni Battista Piranesi", ("36566601",)),
    # LAMA 167, Nature Morte. Villon made the print after Picasso's composition.
    # https://www.invaluable.com/auction-lot/after-pablo-picasso-by-jacques-villon-nature-morte-167-c-7f51d10e7b
    # https://www.christies.com/en/lot/lot-5299895
    ("Invaluable", "After Pablo Picasso by Jacques Villon", "Pablo Picasso", ("208303326",)),
    # Kamelot 2149 includes Chagall's Paris Opera ceiling composition
    # (green arc and central dancers in the lower left print), plus two other works.
    # https://bidspirit.com/ui/lotPage/kamelotauctions/source/catalog/auction/85503/lot/63809/view
    # https://maxsold.com/listing/2471599/marc-chagall-opera-paris-lithograph?offset=0
    ("Invaluable", "Chagall and Stuart Egnal", "Marc Chagall", ("208215272",)),
    # Red Finch 45. Les Tendances Nouvelles, issues 26, 27, 30, 32, 34–36 and 46.
    # https://www.moma.org/collection/works/78183
    ("Drouot", "Kandinsky and others", "Wassily Kandinsky", ("36570598",)),
    # Red Finch 179. Derrière le Miroir 133–134, Maeght 1962, three lithographs.
    # https://emuseum.toledomuseum.org/objects/58617/derriere-le-miroir-der-blaue-reiter-numeros-133134-oct
    ("Drouot", "After Kandinsky, Marc and Rousseau", "Wassily Kandinsky", ("36570730",)),
    # Schwab 456486, L'Univers est crée, Noa Noa. Paul made the woodcut, Pola printed it.
    # https://www.nga.gov/artworks/30260-lunivers-est-cree-creation-universe
    ("Drouot", "Paul & Pola GAUGUIN", "Paul Gauguin", ("36501757",)),
    # Rossini 12, Vœux 1995. The Nice Matin reproduction retains the "after" credit.
    # https://www.rossini.fr/lot/189757/36597854-arman-fernandez-dapres-voeux-1995-reproduction-en-couleur
    # https://www.centrepompidou.fr/en/ressources/personne/crgzbAr
    ("Drouot", "ARMAN Fernandez, d'après", "Arman", ("36597854",)),
    # Hannam's 950, Village girl. Photo 4 shows Kiyoshi Saito's signature and seal.
    # The catalog gives his dates (1907–1997) but spells his surname Sato.
    # https://www.the-saleroom.com/en-gb/auction-catalogues/hannams-auctioneers/catalogue-id-srhan10166/lot-96d9ac68-a55e-4ffd-bb09-b52700fc419b
    # https://www.town.yanaizu.fukushima.jp/bijutsu/en/about/profile/
    ("Drouot", "Kiyoshi Sato", "Kiyoshi Saito", ("36587776",)),
    # Schwab 472014 includes a city view after Rembrandt.
    # https://drouot.com/en/l/36579748-collection-of-views-19th-century-contents-views-of
    ("Drouot", "u. a. nach Rembrandt", "Rembrandt", ("36579748",)),
    # Twents 1040. The catalog names Pablo Picasso in the heading for the six
    # fantasy scenes numbered 16/50. Retain the more qualified signed credit.
    # https://www.epailive.com/goods/26089778
    ("Drouot", "Signed Pablo Picasso", "Pablo Picasso", ("36522134",)),
)
LISTING_CREDITS = SHORT_CREDITS + _QUALIFIED_CREDITS


def _credit_index(entries):
    return {
        (provider, identity, credit): artist
        for provider, credit, artist, identities in entries
        for identity in identities
    }


_CREDITS = _credit_index(SHORT_CREDITS)
_CONTRIBUTORS = _credit_index(_QUALIFIED_CREDITS)


def verified_artist(source: str, source_lot_id: str, credit: str) -> str:
    return _CREDITS.get((source, source_lot_id, credit), "")


def verified_contributor(source: str, source_lot_id: str, credit: str) -> str:
    key = (source, source_lot_id, credit)
    return _CREDITS.get(key) or _CONTRIBUTORS.get(key, "")
