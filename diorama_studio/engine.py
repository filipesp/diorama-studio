import bpy
import bmesh
import math
import random

random.seed(CONFIG["seed"])
MATERIAIS_ANTERIORES = set(bpy.data.materials)
COL_CONTORNO = bpy.data.collections.new("SemContorno")
bpy.context.scene.collection.children.link(COL_CONTORNO)

# V2: perfis de render e reutilizacao de malhas.
PERFIL = CONFIG["quality"]  # FINAL ou PREVIEW
PERMITIR_LIMPEZA = True  # False interrompe antes de apagar objetos
FRAMES = CONFIG["duration"] * 30        # 16 s a 30 fps
RES = {"PREVIEW": 160, "RAPIDA": 330, "FINAL": 330, "ULTRA": 440}[PERFIL]           # resolução do terreno no RENDER (mais = mais detalhe, mais pesado; use número par)
TERRENO_LEVE = True # True = viewport usa metade (RES/2 = 4x menos pontos) p/ tocar mais rápido no Espaço
NUVENS = CONFIG["weather"]       # nuvens fofas no alto, passando devagar (em loop)
CHUVA = CONFIG["weather"] and "floresta" in CONFIG["biomes"]        # chove das nuvens sobre a floresta
TROVOES = True      # raios + trovão quando a chuva está forte
N_RAIOS = 3         # quantos raios por loop
EVENTOS_BIOMA = CONFIG["weather"]  # tempestade de areia (deserto), avalanche (neve), erupção (vulcão)
N_ERUPCOES = 2
CACHOEIRAS = False  # rio que chega na borda vira cachoeira pela lateral do bloco (V7.2: desligado)
BORDA_FECHADA = True  # V7.2: uma bordinha de terra fecha o bloco; a água nunca chega na parede
PEDRINHAS = True    # pedrinhas caindo da borda da frente (o chão "despenca" ali)
METRALHADORA = False  # True = rajadas de traçantes antes do míssil; False = só o míssil
BIOMAS = True       # o caminho alterna deserto -> floresta -> neve -> vulcão (em loop)
ARVORES = "floresta" in CONFIG["biomes"]      # pinheirinhos na floresta (Geometry Nodes, rolam junto com o terreno)
ORDEM_BIOMAS = CONFIG["biomes"]
NB = len(ORDEM_BIOMAS)
# transição: abaixo de LIM_A o bioma some, acima de LIM_B ele é puro (metade puro, metade transição)
LIM_A = 0.0 if NB == 1 else 0.5 + 0.5 * math.cos(math.pi / NB * 1.5)
LIM_B = 1.0 if NB == 1 else 0.5 + 0.5 * math.cos(math.pi / NB * 0.5) - 0.01
DIA_NOITE = CONFIG["daynight"]    # ciclo dia -> pôr do sol -> noite -> amanhecer durante o vídeo (em loop)
SOM = CONFIG["audio"]          # gera o áudio (motor, míssil, explosões, música) e coloca no vídeo
VOL_MOTOR, VOL_EFEITOS, VOL_MUSICA = 0.55, 1.0, 0.6   # volumes da mixagem
TAM = 6.0           # lado do bloco de terreno
FUNDO = -1.2        # base do bloco de terreno
ESTILO_DESENHO = True   # False = visual 3D normal
ESTILO_VISUAL = CONFIG.get("style") or ("PIXEL" if CONFIG.get("pixel") else "NORMAL")   # NORMAL / PIXEL / NEON
PIXEL_ART = ESTILO_VISUAL == "PIXEL"   # V7.8: visual pixel art (pixelado + paleta reduzida)
NEON = ESTILO_VISUAL == "NEON"         # V8.0: cena escura com bordas em neon
VELOC = CONFIG["speed"]       # quanto o terreno anda por quadro (velocidade da nave)
NAVE_Y = -1.1       # posição da nave no bloco (atrás do centro)
NAVE_Z = 0.42       # altura do voo
# LOOP PERFEITO: em FRAMES quadros o terreno anda exatamente uma "volta" (VOLTA).
# Tudo (relevo, cânion, voo) se repete com esse período -> o fim emenda no começo.
VOLTA = VELOC * FRAMES
OMEGA = 2 * math.pi / FRAMES        # frequência base por quadro (fecha o ciclo)
def _freq_loop(f_aprox):
    """Arredonda uma frequência espacial para fechar um número inteiro de ondas na VOLTA."""
    k = max(1, round(f_aprox * VOLTA / (2 * math.pi)))
    return 2 * math.pi * k / VOLTA
CURVA_A1, CURVA_F1 = 0.7, _freq_loop(0.55)     # curvas do caminho da nave (suaves)
CURVA_A2, CURVA_F2 = 0.15, _freq_loop(1.3)

def curva_canion(cy):
    return CURVA_A1 * math.sin(cy * CURVA_F1) + CURVA_A2 * math.sin(cy * CURVA_F2 + 1.0)

def curva_deriv(cy):
    return CURVA_A1 * CURVA_F1 * math.cos(cy * CURVA_F1) + CURVA_A2 * CURVA_F2 * math.cos(cy * CURVA_F2 + 1.0)

# ---------------------------------------------------------------------
# limpar
# ---------------------------------------------------------------------
def hexrgb(h):
    h = h.lstrip('#')
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)

def rgba(h):
    return (*hexrgb(h), 1.0)

# ---------------------------------------------------------------------
# helpers de material
# ---------------------------------------------------------------------
def novo_mat(nome, cor="#ffffff", rough=0.8, emit=0.0):
    m = bpy.data.materials.new(nome)
    m.use_nodes = True
    b = m.node_tree.nodes.get("Principled BSDF")
    b.inputs["Base Color"].default_value = rgba(cor)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = rgba(cor)
        b.inputs["Emission Strength"].default_value = emit
    m.diffuse_color = rgba(cor)
    return m, m.node_tree, b

def ramp(nt, cores):
    """cores = [(posição, '#hex'), ...]"""
    cr = nt.nodes.new("ShaderNodeValToRGB")
    els = cr.color_ramp.elements
    while len(els) < len(cores):
        els.new(0.5)
    for el, (p, c) in zip(els, cores):
        el.position = p
        el.color = rgba(c)
    return cr

def mix_cor(nt, fac_out, a_out, b_out):
    mx = nt.nodes.new("ShaderNodeMix")
    mx.data_type = 'RGBA'
    nt.links.new(fac_out, mx.inputs[0])
    nt.links.new(a_out, mx.inputs[6])
    nt.links.new(b_out, mx.inputs[7])
    return mx.outputs[2]

def map_range(nt, val_out, a, b, c, d, clamp=True):
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.clamp = clamp
    nt.links.new(val_out, mr.inputs["Value"])
    mr.inputs["From Min"].default_value = a
    mr.inputs["From Max"].default_value = b
    mr.inputs["To Min"].default_value = c
    mr.inputs["To Max"].default_value = d
    return mr.outputs["Result"]

# --- terreno: pedra vermelha nas encostas, areia no plano, mato perto da água
m_terreno, nt, b = novo_mat("Terreno", rough=0.95)
tc = nt.nodes.new("ShaderNodeTexCoord")
geo = nt.nodes.new("ShaderNodeNewGeometry")
sep_n = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(geo.outputs["Normal"], sep_n.inputs[0])
sep_p = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc.outputs["Object"], sep_p.inputs[0])
attr = nt.nodes.new("ShaderNodeAttribute")
attr.attribute_name = "coord"
ruido = nt.nodes.new("ShaderNodeTexNoise")
ruido.inputs["Scale"].default_value = 6.0
ruido.inputs["Detail"].default_value = 6.0
nt.links.new(attr.outputs["Vector"], ruido.inputs["Vector"])
# manchas de vegetação na areia
manchas = nt.nodes.new("ShaderNodeTexNoise")
manchas.inputs["Scale"].default_value = 9.0
manchas.inputs["Detail"].default_value = 4.0
nt.links.new(attr.outputs["Vector"], manchas.inputs["Vector"])

def nmath(nt, op, a, b=None):
    """Nó Math de shader; a/b podem ser número ou saída de outro nó."""
    m = nt.nodes.new("ShaderNodeMath")
    m.operation = op
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            m.inputs[i].default_value = v
        else:
            nt.links.new(v, m.inputs[i])
    return m.outputs[0]

def pesos_bioma(nt, u_out):
    """Pesos de cada bioma (na ordem de ORDEM_BIOMAS) que somam 1 e se repetem a cada VOLTA:
    cada bioma ocupa 1/NB do caminho, metade puro e metade em transição suave."""
    if NB == 1:
        v = nt.nodes.new("ShaderNodeValue")
        v.outputs[0].default_value = 1.0
        return [v.outputs[0]]
    ang = nmath(nt, 'MULTIPLY', u_out, 2 * math.pi / VOLTA)
    ss = []
    for k in range(NB):
        r = nmath(nt, 'ADD', nmath(nt, 'MULTIPLY', nmath(nt, 'COSINE', nmath(nt, 'SUBTRACT', ang, 2 * math.pi * k / NB)), 0.5), 0.5)
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.interpolation_type = 'SMOOTHSTEP'
        nt.links.new(r, mr.inputs["Value"])
        mr.inputs["From Min"].default_value = LIM_A
        mr.inputs["From Max"].default_value = LIM_B
        ss.append(mr.outputs["Result"])
    soma = ss[0]
    for s in ss[1:]:
        soma = nmath(nt, 'ADD', soma, s)
    return [nmath(nt, 'DIVIDE', s, soma) for s in ss]

def peso_opcional(nt, pesos, nome):
    if nome in ORDEM_BIOMAS:
        return pesos[ORDEM_BIOMAS.index(nome)]
    v = nt.nodes.new("ShaderNodeValue")
    v.outputs[0].default_value = 0.0
    return v.outputs[0]

def mistura3(nt, cores, pesos):
    """cores[0]*pesos[0] + cores[1]*pesos[1] + cores[2]*pesos[2]"""
    acc = None
    for c, p in zip(cores, pesos):
        sc = nt.nodes.new("ShaderNodeVectorMath")
        sc.operation = 'SCALE'
        nt.links.new(c, sc.inputs[0])
        nt.links.new(p, sc.inputs["Scale"])
        if acc is None:
            acc = sc.outputs[0]
        else:
            ad = nt.nodes.new("ShaderNodeVectorMath")
            ad.operation = 'ADD'
            nt.links.new(acc, ad.inputs[0])
            nt.links.new(sc.outputs[0], ad.inputs[1])
            acc = ad.outputs[0]
    return acc

# inclinação (normal Z baixa = encosta) + altura -> fator de pedra
f_incl = map_range(nt, sep_n.outputs["Z"], 0.93, 0.75, 0.0, 1.0)
f_alt = map_range(nt, sep_p.outputs["Z"], 0.5, 1.2, 0.0, 1.0)
f_pedra = nmath(nt, 'MAXIMUM', f_incl, f_alt)
f_mato = map_range(nt, sep_p.outputs["Z"], 0.02, -0.12, 0.0, 1.0)
f_mato2 = map_range(nt, manchas.outputs["Fac"], 0.58, 0.64, 0.0, 1.0)
f_mato3 = map_range(nt, sep_n.outputs["Z"], 0.9, 0.96, 0.0, 1.0)
f_mato = nmath(nt, 'MAXIMUM', f_mato, nmath(nt, 'MULTIPLY', f_mato2, f_mato3))

# paletas: (chão claro, pedra, vegetação, pedra também no alto?)
PALETAS = {
    "deserto": ([(0.3, "#e98f6e"), (0.7, "#f7b48f")], [(0.3, "#6e0f2e"), (0.7, "#a8264a")],
                [(0.35, "#7e9c8f"), (0.65, "#b9cbb8")], True),
    "floresta": ([(0.3, "#7fb069"), (0.7, "#a9d17f")], [(0.3, "#2c5a37"), (0.7, "#4b7f4c")],
                 [(0.35, "#3a6b3c"), (0.65, "#5c9853")], True),       # morros cobertos de mata
    "neve":   ([(0.3, "#dfe7f3"), (0.7, "#f8fbff")], [(0.3, "#4a5878"), (0.7, "#7e8fb0")],
                [(0.35, "#2f5b4f"), (0.65, "#4f7d6b")], False),     # picos ficam brancos (neve)
    "vulcao":  ([(0.3, "#3b3038"), (0.7, "#5c4a52")], [(0.3, "#1e0d12"), (0.7, "#45161f")],
                [(0.35, "#4a3a3e"), (0.65, "#5e4a4e")], True),
}

def cor_paleta(nome):
    chao_c, pedra_c, mato_c, pedra_no_alto = PALETAS[nome]
    chao = ramp(nt, chao_c); nt.links.new(ruido.outputs["Fac"], chao.inputs[0])
    pedra = ramp(nt, pedra_c); nt.links.new(ruido.outputs["Fac"], pedra.inputs[0])
    mato = ramp(nt, mato_c); nt.links.new(ruido.outputs["Fac"], mato.inputs[0])
    c = mix_cor(nt, f_pedra if pedra_no_alto else f_incl, chao.outputs["Color"], pedra.outputs["Color"])
    return mix_cor(nt, f_mato, c, mato.outputs["Color"])

if BIOMAS:
    at_u = nt.nodes.new("ShaderNodeAttribute")
    at_u.attribute_name = "coord_h"                 # Y = posição ao longo do caminho
    sep_u = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(at_u.outputs["Vector"], sep_u.inputs[0])
    pesos_t = pesos_bioma(nt, sep_u.outputs["Y"])
    w_vulc = peso_opcional(nt, pesos_t, "vulcao")
    cor = mistura3(nt, [cor_paleta(nome) for nome in ORDEM_BIOMAS], pesos_t)
    # vulcão: fendas de lava no chão plano + topo dos picos em brasa (brilha à noite)
    vor = nt.nodes.new("ShaderNodeTexVoronoi")
    vor.feature = 'DISTANCE_TO_EDGE'
    vor.inputs["Scale"].default_value = 7.0
    nt.links.new(attr.outputs["Vector"], vor.inputs["Vector"])
    fenda = map_range(nt, vor.outputs["Distance"], 0.024, 0.0, 0.0, 1.0)
    fenda = nmath(nt, 'MULTIPLY', fenda, nmath(nt, 'SUBTRACT', 1.0, f_pedra))
    brasa = map_range(nt, sep_p.outputs["Z"], 1.4, 2.2, 0.0, 1.0)
    lava_f = nmath(nt, 'MULTIPLY', nmath(nt, 'MAXIMUM', fenda, brasa), w_vulc)
    brilho = nt.nodes.new("ShaderNodeVectorMath")
    brilho.name = "Brilho"                          # estilizar() soma isto depois da tinta de luz
    brilho.operation = 'SCALE'
    brilho.inputs[0].default_value = tuple(3.0 * v for v in hexrgb("#ff5a1a"))
    nt.links.new(lava_f, brilho.inputs["Scale"])
else:
    cor = cor_paleta("deserto")
nt.links.new(cor, b.inputs["Base Color"])
m_terreno.diffuse_color = rgba("#f0a07a")

# --- laterais do bloco: degradê pêssego -> magenta
m_lado, nt, b = novo_mat("Laterais", rough=0.9)
tc = nt.nodes.new("ShaderNodeTexCoord")
sp = nt.nodes.new("ShaderNodeSeparateXYZ")
nt.links.new(tc.outputs["Object"], sp.inputs[0])
f = map_range(nt, sp.outputs["Z"], FUNDO, 0.3, 0.0, 1.0)
gr = ramp(nt, [(0.0, "#c94a73"), (0.55, "#ee8f7c"), (1.0, "#f7b48f")])
nt.links.new(f, gr.inputs[0])
nt.links.new(gr.outputs["Color"], b.inputs["Base Color"])

m_agua, nt, b = novo_mat("Agua", "#7cc6d6", rough=0.08, emit=0.15)
if BIOMAS:
    # a água é um bloco parado: posição no caminho = Y do objeto + quanto o terreno já rolou
    tc_a = nt.nodes.new("ShaderNodeTexCoord")
    sep_a = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc_a.outputs["Object"], sep_a.inputs[0])
    rola = nt.nodes.new("ShaderNodeAttribute")
    rola.attribute_type = 'VIEW_LAYER'
    rola.attribute_name = "tempo_rola"
    u_a = nmath(nt, 'ADD', sep_a.outputs["Y"], rola.outputs["Fac"])
    wa = pesos_bioma(nt, u_a)
    cores_a = []
    COR_AGUA = {"deserto": "#7cc6d6", "floresta": "#4fa8d8", "neve": "#cdeef5", "vulcao": "#ff6a1a"}
    for nome in ORDEM_BIOMAS:                         # água, rio azul, gelo, lava
        rgbn = nt.nodes.new("ShaderNodeRGB")
        rgbn.outputs[0].default_value = rgba(COR_AGUA[nome])
        cores_a.append(rgbn.outputs[0])
    nt.links.new(mistura3(nt, cores_a, wa), b.inputs["Base Color"])
    brilho = nt.nodes.new("ShaderNodeVectorMath")
    brilho.name = "Brilho"
    brilho.operation = 'SCALE'
    brilho.inputs[0].default_value = tuple(2.5 * v for v in hexrgb("#ff5a1a"))
    nt.links.new(peso_opcional(nt, wa, "vulcao"), brilho.inputs["Scale"])
m_maquina, _, _ = novo_mat("Maquina", "#3fae93", rough=0.6)
m_maquina2, _, _ = novo_mat("MaquinaEsc", "#23806c", rough=0.6)
m_metal, _, _ = novo_mat("Metal", "#1f3b3a", rough=0.35)
m_lampada, _, _ = novo_mat("Lampada", "#fff1c4", emit=8.0)
m_motor, _, _ = novo_mat("Motor", "#7ff3ff", emit=12.0)
m_nave, _, _ = novo_mat("Nave", "#c9d4d6", rough=0.3)

# --- fundo: cor lisa e clara (combina com o deserto)
m_chao, _, _ = novo_mat("Chao", "#f4e3d3", rough=0.9)

# ---------------------------------------------------------------------
# malha base do terreno: grade em cima + "saia" lateral + fundo
# ---------------------------------------------------------------------
bm = bmesh.new()
h = TAM / 2
# com TERRENO_LEVE a malha base tem metade da resolução; o Geometry Nodes
# subdivide 1 vez no render (volta a RES) e não subdivide no viewport (4x mais leve)
RB = RES // 2 if TERRENO_LEVE else RES
grade = [[bm.verts.new((-h + TAM * i / RB, -h + TAM * j / RB, 0.0)) for j in range(RB + 1)]
         for i in range(RB + 1)]
for i in range(RB):
    for j in range(RB):
        fc = bm.faces.new((grade[i][j], grade[i + 1][j], grade[i + 1][j + 1], grade[i][j + 1]))
        fc.smooth = True
        fc.material_index = 0
borda = ([grade[i][0] for i in range(RB + 1)] +
         [grade[RB][j] for j in range(1, RB + 1)] +
         [grade[i][RB] for i in range(RB - 1, -1, -1)] +
         [grade[0][j] for j in range(RB - 1, 0, -1)])
baixo = [bm.verts.new((v.co.x, v.co.y, FUNDO)) for v in borda]
n = len(borda)
for k in range(n):
    a, b2 = borda[k], borda[(k + 1) % n]
    fc = bm.faces.new((a, baixo[k], baixo[(k + 1) % n], b2))
    fc.material_index = 1
fc = bm.faces.new(list(reversed(baixo)))
fc.material_index = 1
bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
me = bpy.data.meshes.new("Terreno")
bm.to_mesh(me)
bm.free()
terreno = bpy.data.objects.new("Terreno", me)
bpy.context.scene.collection.objects.link(terreno)
me.materials.append(m_terreno)
me.materials.append(m_lado)

# ---------------------------------------------------------------------
# Geometry Nodes: o relevo (montanhas + detalhe + rio), animado por "Tempo"
# ---------------------------------------------------------------------
ng = bpy.data.node_groups.new("Relevo_Procedural", 'GeometryNodeTree')
ng.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
ng.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
s_tempo = ng.interface.new_socket("Tempo", in_out='INPUT', socket_type='NodeSocketFloat')
s_alt = ng.interface.new_socket("Altura Montanhas", in_out='INPUT', socket_type='NodeSocketFloat')
s_esc = ng.interface.new_socket("Escala", in_out='INPUT', socket_type='NodeSocketFloat')
s_rio = ng.interface.new_socket("Rio", in_out='INPUT', socket_type='NodeSocketFloat')
s_seed = ng.interface.new_socket("Semente", in_out='INPUT', socket_type='NodeSocketFloat')
s_alt.default_value, s_esc.default_value, s_rio.default_value = CONFIG["height"], 0.5, 1.0
s_det = ng.interface.new_socket("Detalhe Total", in_out='INPUT', socket_type='NodeSocketFloat')
s_det.default_value = 0.0     # 1 = força a resolução do render também no viewport

N_ = ng.nodes
L_ = ng.links
gi = N_.new("NodeGroupInput")
go = N_.new("NodeGroupOutput")
pos = N_.new("GeometryNodeInputPosition")
sepz = N_.new("ShaderNodeSeparateXYZ")
L_.new(pos.outputs[0], sepz.inputs[0])
# o terreno "rola" no eixo Y: coord = posição + (0, Tempo, 0)
desloc = N_.new("ShaderNodeCombineXYZ")
L_.new(gi.outputs["Tempo"], desloc.inputs["Y"])
coord_n = N_.new("ShaderNodeVectorMath")
coord_n.operation = 'ADD'
L_.new(pos.outputs[0], coord_n.inputs[0])
L_.new(desloc.outputs[0], coord_n.inputs[1])
sepc = N_.new("ShaderNodeSeparateXYZ")
L_.new(coord_n.outputs[0], sepc.inputs[0])

def gmath(op, a, b=None, val_b=None):
    m = N_.new("ShaderNodeMath")
    m.operation = op
    if isinstance(a, (int, float)):
        m.inputs[0].default_value = a
    else:
        L_.new(a, m.inputs[0])
    if b is not None:
        L_.new(b, m.inputs[1])
    elif val_b is not None:
        m.inputs[1].default_value = val_b
    return m.outputs[0]

def gmap(val, a, b, c, d):
    mr = N_.new("ShaderNodeMapRange")
    mr.clamp = True
    L_.new(val, mr.inputs["Value"])
    mr.inputs["From Min"].default_value = a
    mr.inputs["From Max"].default_value = b
    mr.inputs["To Min"].default_value = c
    mr.inputs["To Max"].default_value = d
    return mr.outputs["Result"]

# coordenada "em círculo" para o ruído: andar uma VOLTA no Y dá a volta completa,
# então o relevo se repete exatamente (loop perfeito) sem esticar o ruído.
u_rola = sepc.outputs["Y"]
RAIO = VOLTA / (2 * math.pi)
ang = gmath('MULTIPLY', u_rola, val_b=2 * math.pi / VOLTA)
cp = N_.new("ShaderNodeCombineXYZ")
L_.new(sepc.outputs["X"], cp.inputs["X"])
L_.new(gmath('MULTIPLY', gmath('COSINE', ang), val_b=RAIO), cp.inputs["Y"])
L_.new(gmath('MULTIPLY', gmath('SINE', ang), val_b=RAIO), cp.inputs["Z"])
coord = cp.outputs[0]
# coordenada "reta" (para a hachura), dobrada em 0..VOLTA, + cópia deslocada e mistura
u_mod = gmath('FLOORED_MODULO', u_rola, val_b=VOLTA)
ch1 = N_.new("ShaderNodeCombineXYZ")
L_.new(sepc.outputs["X"], ch1.inputs["X"]); L_.new(u_mod, ch1.inputs["Y"]); L_.new(sepc.outputs["Z"], ch1.inputs["Z"])
ch2 = N_.new("ShaderNodeCombineXYZ")
L_.new(sepc.outputs["X"], ch2.inputs["X"]); L_.new(gmath('SUBTRACT', u_mod, val_b=VOLTA), ch2.inputs["Y"])
L_.new(sepc.outputs["Z"], ch2.inputs["Z"])
_mist = N_.new("ShaderNodeMapRange")
_mist.interpolation_type = 'SMOOTHSTEP'
L_.new(u_mod, _mist.inputs["Value"])
_mist.inputs["From Min"].default_value = VOLTA - 3.0
_mist.inputs["From Max"].default_value = VOLTA
mist_h = _mist.outputs["Result"]

def gnoise(escala_out=None, escala=1.0, w_out=None, detalhe=8.0, rough=0.55, ridged=False):
    nz = N_.new("ShaderNodeTexNoise")
    nz.noise_dimensions = '4D'
    if ridged:
        try:
            nz.noise_type = 'RIDGED_MULTIFRACTAL'
        except Exception:
            pass
    L_.new(coord, nz.inputs["Vector"])
    if escala_out is not None:
        L_.new(escala_out, nz.inputs["Scale"])
    else:
        nz.inputs["Scale"].default_value = escala
    if w_out is not None:
        L_.new(w_out, nz.inputs["W"])
    nz.inputs["Detail"].default_value = detalhe
    nz.inputs["Roughness"].default_value = rough
    return nz.outputs["Fac"]

tempo = gi.outputs["Tempo"]
# montanhas: ruído grande, só a parte de cima vira pico
n1 = gnoise(escala_out=gi.outputs["Escala"], w_out=gi.outputs["Semente"], detalhe=10.0, rough=0.52)
mont = gmap(n1, 0.52, 0.76, 0.0, 1.0)
mont = gmath('POWER', mont, val_b=1.5)
# cristas: ruído fino que "rasga" as montanhas
n_cr = gnoise(escala=1.5, w_out=gmath('ADD', gi.outputs["Semente"], val_b=5.0), detalhe=8.0, rough=0.5)
cr = gmath('ADD', gmath('MULTIPLY', n_cr, val_b=0.9), val_b=0.55)
mont = gmath('MULTIPLY', mont, cr)
# montanhas "de fundo" garantidas longe do cânion (para sempre ter o que desviar)
n_b = gnoise(escala=0.8, w_out=gmath('ADD', gi.outputs["Semente"], val_b=21.0), detalhe=6.0, rough=0.5)
mont = gmath('MAXIMUM', mont, gmath('MULTIPLY', gmap(n_b, 0.57, 0.74, 0.0, 1.0), val_b=0.85))
# cânion por onde a nave passa: x = curva(coordY)
cy = sepc.outputs["Y"]
curva = gmath('ADD',
              gmath('MULTIPLY', gmath('SINE', gmath('MULTIPLY', cy, val_b=CURVA_F1)), val_b=CURVA_A1),
              gmath('MULTIPLY', gmath('SINE', gmath('ADD', gmath('MULTIPLY', cy, val_b=CURVA_F2), val_b=1.0)),
                    val_b=CURVA_A2))
dist_c = gmath('ABSOLUTE', gmath('SUBTRACT', sepc.outputs["X"], curva))
mont = gmath('MULTIPLY', mont, gmap(dist_c, 0.8, 1.25, 0.0, 1.0))   # corredor livre pra nave
# montanhas mais baixas perto das bordas da frente (para a nave não sumir atrás delas)
borda_x = gmap(sepz.outputs["X"], TAM / 2 - 1.1, TAM / 2 - 0.1, 1.0, 0.35)
borda_y = gmap(sepz.outputs["Y"], -(TAM / 2 - 1.1), -(TAM / 2 - 0.1), 1.0, 0.35)
mont = gmath('MULTIPLY', mont, gmath('MINIMUM', borda_x, borda_y))
altura = gmath('MULTIPLY', mont, gi.outputs["Altura Montanhas"])
# dunas / detalhe do chão
n2 = gnoise(escala=4.0, w_out=gi.outputs["Semente"], detalhe=6.0, rough=0.5)
altura = gmath('ADD', altura, gmath('MULTIPLY', gmath('SUBTRACT', n2, val_b=0.45), val_b=0.12))
# rio independente da nave: aparece em trechos, some e volta com outra forma
n_r = gnoise(escala=0.6, w_out=gmath('ADD', gi.outputs["Semente"], val_b=31.0), detalhe=3.0, rough=0.5)
n3 = gnoise(escala=3.0, w_out=gi.outputs["Semente"], detalhe=3.0, rough=0.5)
dist_r = gmath('ADD', gmath('ABSOLUTE', gmath('SUBTRACT', n_r, val_b=0.5)),
               gmath('MULTIPLY', gmath('SUBTRACT', n3, val_b=0.5), val_b=0.02))
# largura variando ao longo do rio
n_w = gnoise(escala=1.2, w_out=gmath('ADD', gi.outputs["Semente"], val_b=37.0), detalhe=2.0, rough=0.4)
larg_r = gmath('ADD', 0.006, gmath('MULTIPLY', n_w, val_b=0.022))
canal = gmath('SUBTRACT', 1.0, gmath('DIVIDE', gmath('SUBTRACT', dist_r, larg_r), val_b=0.012))
canal = gmap(canal, 0.0, 1.0, 0.0, 1.0)            # limita entre 0 e 1
# trechos: o rio só existe onde outra "máscara" deixa (ele some e reaparece)
n_m = gnoise(escala=0.4, w_out=gmath('ADD', gi.outputs["Semente"], val_b=41.0), detalhe=2.0, rough=0.4)
canal = gmath('MULTIPLY', canal, gmap(n_m, 0.5, 0.58, 0.0, 1.0))
# lagoinhas de vez em quando
n_l = gnoise(escala=1.1, w_out=gmath('ADD', gi.outputs["Semente"], val_b=53.0), detalhe=3.0, rough=0.5)
canal = gmath('MAXIMUM', canal, gmap(n_l, 0.72, 0.75, 0.0, 1.0))
# não corta montanhas
canal = gmath('MULTIPLY', canal, gmap(mont, 0.0, 0.12, 1.0, 0.0))
canal = gmath('MULTIPLY', canal, gi.outputs["Rio"])
altura = gmath('SUBTRACT', altura, gmath('MULTIPLY', canal, val_b=0.22))

# V7.1: a montanha da cachoeira faz parte do MUNDO que rola (não do bloco):
# fica presa num ponto fixo da coordenada rolante, no meio da faixa da floresta.
# Assim ela entra por um lado do bloco, atravessa junto com o chão e sai pelo outro,
# sem aparecer do nada e sem ficar parada enquanto o resto anda.
# V7.3: pico rochoso estreito (não mais um bloco gordo de topo plano). A água sai de uma
# beirada (V7_LIP) na face virada para a câmera e cai num poço que vira o rio.
V7_H = max(0.5, min(1.0, CONFIG['height'] * 0.38))
V7_LIP_X, V7_LIP_Z = -2.36, 0.8 * V7_H
V7_PROFILE = [(-3.0,0.5*V7_H),(-2.78,V7_H),(-2.56,0.93*V7_H),(-2.42,0.83*V7_H),(V7_LIP_X,V7_LIP_Z),
              (-2.22,0.06),(-2.08,-0.17),(-1.6,-0.19),(0.55,-0.20)]
V7_U0 = (VOLTA * ORDEM_BIOMAS.index('floresta') / NB) if 'floresta' in ORDEM_BIOMAS else 0.0
# só cabe se a faixa da floresta for larga o bastante e a volta maior que o bloco
CACHOEIRA_V7 = ('floresta' in ORDEM_BIOMAS and CONFIG['weather']
                and VOLTA >= TAM + 3.0 and (NB == 1 or VOLTA / NB >= 2.6))

def v7_y_local(f):
    """Posição Y (no bloco) do centro da montanha no quadro f; pode estar fora do bloco."""
    return (V7_U0 - VELOC * (f - 1) + VOLTA / 2) % VOLTA - VOLTA / 2

if CACHOEIRA_V7:
    v7_active = 1.0
    v7_rel = gmath('SUBTRACT', gmath('FLOORED_MODULO', gmath('ADD', sepc.outputs['Y'],
                   val_b=VOLTA / 2 - V7_U0), val_b=VOLTA), val_b=VOLTA / 2)
    v7_x = sepz.outputs['X']; v7_dy = gmath('ABSOLUTE', v7_rel)
    v7_profile = gmath('ADD', V7_PROFILE[0][1], val_b=0.0)
    for (xa,za),(xb,zb) in zip(V7_PROFILE,V7_PROFILE[1:]):
        v7_profile = gmath('ADD', v7_profile, gmap(v7_x,xa,xb,0.0,zb-za))
    # a parte acima do chão afina para os lados (pico, não muralha)
    v7_pos = gmath('MAXIMUM', v7_profile, val_b=0.0)
    v7_neg = gmath('MINIMUM', v7_profile, val_b=0.0)
    v7_pos = gmath('MULTIPLY', v7_pos, gmap(v7_dy, 0.0, 0.55, 1.0, 0.12))
    # pedra irregular (mesmo ruído das cristas, que rola junto), mais calma na beirada da água
    v7_rocha = gmath('MULTIPLY', gmath('SUBTRACT', n_cr, val_b=0.5),
                     gmath('MULTIPLY', gmap(v7_x, V7_LIP_X - 0.08, V7_LIP_X + 0.04, 0.42 * V7_H, 0.0),
                           gmap(v7_dy, 0.06, 0.22, 0.25, 1.0)))
    v7_profile = gmath('ADD', gmath('ADD', v7_pos, v7_neg), v7_rocha)
    # pico estreito; poço e canal mais estreitos ainda
    v7_width = gmap(v7_x,-2.3,-1.9,0.42,0.30)
    v7_side = gmath('SUBTRACT', v7_dy, v7_width)
    v7_mask = gmath('MULTIPLY', gmap(v7_side,0.0,0.25,1.0,0.0), gmap(v7_x,0.55,0.85,1.0,0.0))
    altura = gmath('ADD', altura, gmath('MULTIPLY',v7_mask,gmath('SUBTRACT',v7_profile,altura)))
    v7_tree_clear = gmath('MULTIPLY', gmap(v7_dy,0.5,0.68,1.0,0.0),
                          gmath('MULTIPLY', gmap(v7_x,0.55,0.85,1.0,0.0), gmap(v7_x,-2.62,-2.5,0.0,1.0)))

# V7.2: perto das paredes o chão nunca fica abaixo da água: rios e lagos terminam
# numa margem antes da borda, então nada de água aparece vazando pela lateral.
if BORDA_FECHADA:
    v72_d = gmath('MAXIMUM', gmath('ABSOLUTE', sepz.outputs['X']), gmath('ABSOLUTE', sepz.outputs['Y']))
    v72_rim = gmap(v72_d, TAM / 2 - 0.22, TAM / 2 - 0.07, 0.0, 1.0)
    v72_alvo = gmath('MAXIMUM', altura, val_b=-0.02)
    altura = gmath('ADD', altura, gmath('MULTIPLY', v72_rim, gmath('SUBTRACT', v72_alvo, altura)))

comb = N_.new("ShaderNodeCombineXYZ")
L_.new(altura, comb.inputs["Z"])
sel = N_.new("FunctionNodeCompare")
sel.data_type = 'FLOAT'
sel.operation = 'GREATER_THAN'
L_.new(sepz.outputs["Z"], sel.inputs[0])
sel.inputs[1].default_value = FUNDO * 0.25   # só a parte de cima sobe (a saia fica reta)
setp = N_.new("GeometryNodeSetPosition")
if TERRENO_LEVE:
    # render: subdivide 1x (volta a RES); viewport: malha leve, a não ser com "Detalhe Total" = 1
    isv = N_.new("GeometryNodeIsViewport")
    nivel = gmath('MAXIMUM', gmath('SUBTRACT', 1.0, isv.outputs[0]), gi.outputs["Detalhe Total"])
    subd = N_.new("GeometryNodeSubdivideMesh")
    L_.new(gi.outputs["Geometry"], subd.inputs["Mesh"])
    L_.new(nivel, subd.inputs["Level"])
    L_.new(subd.outputs[0], setp.inputs["Geometry"])
else:
    L_.new(gi.outputs["Geometry"], setp.inputs["Geometry"])
L_.new(sel.outputs["Result"], setp.inputs["Selection"])
L_.new(comb.outputs[0], setp.inputs["Offset"])
# guarda a coordenada que rola, para o material andar junto com o terreno
store = N_.new("GeometryNodeStoreNamedAttribute")
store.data_type = 'FLOAT_VECTOR'
store.domain = 'POINT'
store.inputs["Name"].default_value = "coord"
L_.new(setp.outputs[0], store.inputs["Geometry"])
L_.new(coord, store.inputs["Value"])
geo_atual = store.outputs[0]
for nome_a, tipo_a, val_a in (("coord_h", 'FLOAT_VECTOR', ch1.outputs[0]),
                              ("coord_h2", 'FLOAT_VECTOR', ch2.outputs[0]),
                              ("mist_h", 'FLOAT', mist_h)):
    st = N_.new("GeometryNodeStoreNamedAttribute")
    st.data_type = tipo_a
    st.domain = 'POINT'
    st.inputs["Name"].default_value = nome_a
    L_.new(geo_atual, st.inputs["Geometry"])
    L_.new(val_a, st.inputs["Value"])
    geo_atual = st.outputs[0]

# ---------------------------------------------------------------------
# ÁRVORES da floresta: uma grade de pontos "presa" ao chão que rola.
# A grade anda junto com o terreno (desloca mod CEL) e cada ponto tem um
# número fixo no mundo -> a mesma árvore continua no mesmo lugar ao passar,
# e na VOLTA tudo se repete (loop perfeito).
# ---------------------------------------------------------------------
if ARVORES and BIOMAS:
    m_arvore, _, _ = novo_mat("Arvore", "#2f6b3a", rough=0.9)
    m_arvore2, _, _ = novo_mat("ArvoreClara", "#4f8f45", rough=0.9)
    m_tronco, _, _ = novo_mat("Tronco", "#6b4a32", rough=0.9)
    NU = max(1, round(VOLTA / 0.15))
    CEL = VOLTA / NU                                   # tamanho da célula (fecha a VOLTA)
    NX = int(TAM / CEL) + 1
    SX = (NX - 1) * CEL
    grade_a = N_.new("GeometryNodeMeshGrid")
    grade_a.inputs["Size X"].default_value = SX
    grade_a.inputs["Size Y"].default_value = SX + CEL
    grade_a.inputs["Vertices X"].default_value = NX
    grade_a.inputs["Vertices Y"].default_value = NX + 1
    pts_a = N_.new("GeometryNodeMeshToPoints")
    L_.new(grade_a.outputs["Mesh"], pts_a.inputs["Mesh"])
    pos_a = N_.new("GeometryNodeInputPosition")
    sp_a = N_.new("ShaderNodeSeparateXYZ")
    L_.new(pos_a.outputs[0], sp_a.inputs[0])
    ix = gmath('ROUND', gmath('DIVIDE', gmath('ADD', sp_a.outputs["X"], val_b=SX / 2), val_b=CEL))
    iy = gmath('ROUND', gmath('DIVIDE', gmath('ADD', sp_a.outputs["Y"], val_b=(SX + CEL) / 2), val_b=CEL))
    passo = gmath('FLOOR', gmath('DIVIDE', tempo, val_b=CEL))          # quantas células já rolaram
    linha = gmath('FLOORED_MODULO', gmath('ADD', iy, passo), val_b=NU)  # linha "no mundo"
    id_a = gmath('ADD', gmath('MULTIPLY', ix, val_b=NU), linha)
    # grava o número da árvore ANTES de mover o ponto: depois de mover, a posição
    # não serve mais para calcular o número (era isso que fazia as árvores piscarem)
    st_id = N_.new("GeometryNodeStoreNamedAttribute")
    st_id.data_type = 'INT'
    st_id.domain = 'POINT'
    st_id.inputs["Name"].default_value = "id_arvore"
    L_.new(pts_a.outputs[0], st_id.inputs["Geometry"])
    L_.new(gmath('ROUND', id_a), st_id.inputs["Value"])
    le_id = N_.new("GeometryNodeInputNamedAttribute")
    le_id.data_type = 'INT'
    le_id.inputs["Name"].default_value = "id_arvore"

    def sorteio_a(semente, mn=0.0, mx=1.0):
        rv = N_.new("FunctionNodeRandomValue")
        rv.data_type = 'FLOAT'
        ent = [s for s in rv.inputs if s.type == 'VALUE' and s.name in ("Min", "Max")]
        ent[0].default_value, ent[1].default_value = mn, mx
        L_.new(le_id.outputs["Attribute"], rv.inputs["ID"])
        rv.inputs["Seed"].default_value = semente
        return next(s for s in rv.outputs if s.type == 'VALUE')

    # posição: grade deslocada (rola com o chão) + sorteio dentro da célula.
    # o resto usa o MESMO "passo" do número da linha (senão, na virada de linha, a grade pula)
    y_rola = gmath('SUBTRACT', sp_a.outputs["Y"],
                   gmath('SUBTRACT', tempo, gmath('MULTIPLY', passo, val_b=CEL)))
    pa = N_.new("ShaderNodeCombineXYZ")
    L_.new(gmath('ADD', sp_a.outputs["X"], gmath('MULTIPLY', sorteio_a(1, -0.4, 0.4), val_b=CEL)), pa.inputs["X"])
    L_.new(gmath('ADD', y_rola, gmath('MULTIPLY', sorteio_a(2, -0.4, 0.4), val_b=CEL)), pa.inputs["Y"])
    setp_a = N_.new("GeometryNodeSetPosition")
    L_.new(st_id.outputs[0], setp_a.inputs["Geometry"])
    L_.new(pa.outputs[0], setp_a.inputs["Position"])
    # sobe até o chão: o mesmo campo de altura do terreno, avaliado em cada ponto
    alt_a = N_.new("ShaderNodeCombineXYZ")
    L_.new(gmath('SUBTRACT', altura, val_b=0.015), alt_a.inputs["Z"])
    setp_b = N_.new("GeometryNodeSetPosition")
    L_.new(setp_a.outputs[0], setp_b.inputs["Geometry"])
    L_.new(alt_a.outputs[0], setp_b.inputs["Offset"])
    # peso da floresta no ponto (mesma conta do material, em nós de geometria)
    ang_b = gmath('MULTIPLY', u_rola, val_b=2 * math.pi / VOLTA)
    ss_b = []
    for k in range(NB):
        r = gmath('ADD', gmath('MULTIPLY', gmath('COSINE', gmath('SUBTRACT', ang_b, val_b=2 * math.pi * k / NB)),
                               val_b=0.5), val_b=0.5)
        mr = N_.new("ShaderNodeMapRange")
        mr.interpolation_type = 'SMOOTHSTEP'
        L_.new(r, mr.inputs["Value"])
        mr.inputs["From Min"].default_value = LIM_A
        mr.inputs["From Max"].default_value = LIM_B
        ss_b.append(mr.outputs["Result"])
    soma_b = ss_b[0]
    for s in ss_b[1:]:
        soma_b = gmath('ADD', soma_b, s)
    w_flor = gmath('DIVIDE', ss_b[ORDEM_BIOMAS.index("floresta")], soma_b) if NB > 1 else gmath("ADD", 1.0, val_b=0.0)
    cresce = gmap(w_flor, 0.2, 0.65, 0.0, 1.0)         # árvores crescem/somem na troca de bioma
    # onde pode ter árvore: floresta, fora do corredor da nave, fora d'água, longe da borda
    ok = cresce
    for termo in (gmap(dist_c, 0.95, 1.05, 0.0, 1.0),              # corredor livre (asas da nave)
                  gmap(canal, 0.03, 0.0, 0.0, 1.0),                 # não nasce no rio
                  gmap(altura, -0.05, -0.01, 0.0, 1.0),
                  gmap(altura, 1.1, 1.5, 1.0, 0.0),                 # nem nos picos mais altos
                  gmap(gmath('ABSOLUTE', sepz.outputs["X"]), TAM / 2 - 0.16, TAM / 2 - 0.08, 1.0, 0.0),
                  gmap(gmath('ABSOLUTE', sepz.outputs["Y"]), TAM / 2 - 0.16, TAM / 2 - 0.08, 1.0, 0.0)):
        ok = gmath('MULTIPLY', ok, termo)
    if CACHOEIRA_V7:
        ok = gmath('MULTIPLY',ok,gmath('SUBTRACT',1.0,v7_tree_clear))
    tira = N_.new("FunctionNodeCompare")
    tira.data_type = 'FLOAT'
    tira.operation = 'GREATER_THAN'
    L_.new(sorteio_a(3), tira.inputs[0])
    L_.new(gmath('MULTIPLY', gmath('MINIMUM', gmath('MULTIPLY', ok, val_b=4.0), val_b=1.0), val_b=0.8),
           tira.inputs[1])
    del_a = N_.new("GeometryNodeDeleteGeometry")
    del_a.domain = 'POINT'
    L_.new(setp_b.outputs[0], del_a.inputs["Geometry"])
    L_.new(tira.outputs[0], del_a.inputs["Selection"])

    # o pinheirinho: tronco + duas "saias" de cone
    def peca_a(tipo, raio1, raio2, prof, z, mat, lados=7):
        if tipo == 'cone':
            nd = N_.new("GeometryNodeMeshCone")
            nd.inputs["Vertices"].default_value = lados
            nd.inputs["Radius Top"].default_value = raio2
            nd.inputs["Radius Bottom"].default_value = raio1
        else:
            nd = N_.new("GeometryNodeMeshCylinder")
            nd.inputs["Vertices"].default_value = lados
            nd.inputs["Radius"].default_value = raio1
        nd.inputs["Depth"].default_value = prof
        tr = N_.new("GeometryNodeTransform")
        L_.new(nd.outputs["Mesh"], tr.inputs["Geometry"])
        tr.inputs["Translation"].default_value = (0, 0, z + prof / 2)
        sm = N_.new("GeometryNodeSetMaterial")
        L_.new(tr.outputs[0], sm.inputs["Geometry"])
        sm.inputs["Material"].default_value = mat
        return sm.outputs[0]

    junta_a = N_.new("GeometryNodeJoinGeometry")
    for (tipo, r1, r2, prof, z, mat) in (('cil', 0.016, 0, 0.07, 0.0, m_tronco),
                                        ('cone', 0.085, 0.0, 0.17, 0.05, m_arvore),
                                        ('cone', 0.062, 0.0, 0.14, 0.14, m_arvore2)):
        L_.new(peca_a(tipo, r1, r2, prof, z, mat), junta_a.inputs[0])
    inst_a = N_.new("GeometryNodeInstanceOnPoints")
    L_.new(del_a.outputs[0], inst_a.inputs["Points"])
    L_.new(junta_a.outputs[0], inst_a.inputs["Instance"])
    rot_a = N_.new("ShaderNodeCombineXYZ")
    L_.new(sorteio_a(4, 0.0, 6.283), rot_a.inputs["Z"])
    L_.new(rot_a.outputs[0], inst_a.inputs["Rotation"])
    esc_a = gmath('MULTIPLY', sorteio_a(5, 0.7, 1.3), gmap(cresce, 0.0, 1.0, 0.35, 1.0))
    esc_a = gmath('MULTIPLY', esc_a, gmap(dist_c, 1.0, 1.5, 0.6, 1.0))   # mais baixas na beira do corredor
    L_.new(esc_a, inst_a.inputs["Scale"])
    real_a = N_.new("GeometryNodeRealizeInstances")
    L_.new(inst_a.outputs[0], real_a.inputs[0])
    junta_t = N_.new("GeometryNodeJoinGeometry")
    L_.new(geo_atual, junta_t.inputs[0])
    L_.new(real_a.outputs[0], junta_t.inputs[0])
    geo_atual = junta_t.outputs[0]
L_.new(geo_atual, go.inputs[0])

mod = terreno.modifiers.new("Relevo", 'NODES')
mod.node_group = ng
def set_input(ident, val, frame=None):
    """Define (e opcionalmente anima) uma entrada do modificador. Funciona no 4.x e no 5.x."""
    novo = getattr(getattr(mod, "properties", None), "inputs", None)
    if novo is not None and hasattr(novo, ident):          # Blender 5.x
        item = getattr(novo, ident)
        item.value = val
        if frame is not None:
            item.keyframe_insert("value", frame=frame)
    else:                                                  # Blender 4.x
        mod[ident] = val
        if frame is not None:
            mod.keyframe_insert(data_path=f'["{ident}"]', frame=frame)

set_input(s_alt.identifier, CONFIG["height"])
set_input(s_esc.identifier, 0.5)
set_input(s_seed.identifier, 0.0)
set_input(s_rio.identifier, 1.0)
# anima o Tempo: um quadro-chave por quadro (velocidade constante em qualquer versão)
cena_rola = bpy.context.scene
for f in range(1, FRAMES + 1):
    set_input(s_tempo.identifier, VELOC * (f - 1), frame=f)
    cena_rola["tempo_rola"] = VELOC * (f - 1)         # a água usa isto para saber o bioma
    cena_rola.keyframe_insert('["tempo_rola"]', frame=f)

# água dentro do bloco
bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, (FUNDO + 0.5 - 0.08) / 2 - 0.25))
agua = bpy.context.active_object
agua.name = "Agua"
agua.scale = (TAM - 0.01, TAM - 0.01, 0.1)
agua.location.z = -0.12
bpy.ops.object.transform_apply(scale=True)
agua.data.materials.append(m_agua)

# ---------------------------------------------------------------------
# CACHOEIRAS: onde um rio chega na borda do bloco, a água escorre pela
# lateral até o chão (nos lados que a câmera vê), com espuma embaixo.
# No vulcão vira cascata de lava; na neve, gelo.
# ---------------------------------------------------------------------
NIVEL = -0.07                                       # superfície da água
if CACHOEIRAS:
    m_cach, nt, b = novo_mat("Cachoeira", "#7cc6d6", rough=0.1, emit=0.2)
    tc_c = nt.nodes.new("ShaderNodeTexCoord")
    sep_c = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(tc_c.outputs["Object"], sep_c.inputs[0])
    rola_c = nt.nodes.new("ShaderNodeAttribute")
    rola_c.attribute_type = 'VIEW_LAYER'
    rola_c.attribute_name = "tempo_rola"
    # faixas descendo: fase = altura + tempo (fecha o loop: nº inteiro de ciclos na VOLTA)
    fase = nmath(nt, 'ADD', nmath(nt, 'MULTIPLY', sep_c.outputs["Z"], 7.0),
                 nmath(nt, 'MULTIPLY', rola_c.outputs["Fac"], 150.0 / VOLTA))
    fase = nmath(nt, 'ADD', fase, nmath(nt, 'MULTIPLY', nmath(nt, 'SINE', nmath(
        nt, 'MULTIPLY', nmath(nt, 'ADD', sep_c.outputs["X"], sep_c.outputs["Y"]), 31.0)), 0.35))
    onda_c = nmath(nt, 'SINE', nmath(nt, 'MULTIPLY', fase, 2 * math.pi))
    faixa_c = map_range(nt, onda_c, 0.55, 0.85, 0.0, 1.0)
    if BIOMAS:
        u_c = nmath(nt, 'ADD', sep_c.outputs["Y"], rola_c.outputs["Fac"])
        wc = pesos_bioma(nt, u_c)
        cores_c = []
        for nome in ORDEM_BIOMAS:
            rgbn = nt.nodes.new("ShaderNodeRGB")
            rgbn.outputs[0].default_value = rgba(COR_AGUA[nome])
            cores_c.append(rgbn.outputs[0])
        base_c = mistura3(nt, cores_c, wc)
        brilho = nt.nodes.new("ShaderNodeVectorMath")
        brilho.name = "Brilho"
        brilho.operation = 'SCALE'
        brilho.inputs[0].default_value = tuple(2.5 * v for v in hexrgb("#ff5a1a"))
        nt.links.new(peso_opcional(nt, wc, "vulcao"), brilho.inputs["Scale"])
    else:
        rgbn = nt.nodes.new("ShaderNodeRGB")
        rgbn.outputs[0].default_value = rgba("#7cc6d6")
        base_c = rgbn.outputs[0]
    branco = nt.nodes.new("ShaderNodeRGB")
    branco.outputs[0].default_value = rgba("#f2fbff")
    nt.links.new(mix_cor(nt, faixa_c, base_c, branco.outputs[0]), b.inputs["Base Color"])
    m_espuma, _, _ = novo_mat("Espuma", "#f4fbff", rough=1.0)

    gc = bpy.data.node_groups.new("Cachoeira", 'GeometryNodeTree')
    gc.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
    gc.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
    Nc, Lc = gc.nodes, gc.links
    gi_c = Nc.new("NodeGroupInput")
    go_c = Nc.new("NodeGroupOutput")
    info_t = Nc.new("GeometryNodeObjectInfo")
    info_t.inputs["Object"].default_value = terreno
    junta_c = Nc.new("GeometryNodeJoinGeometry")
    N_BORDA = 240
    passo_b = TAM / N_BORDA
    H_C = NIVEL - FUNDO
    tempo_c = Nc.new("GeometryNodeInputSceneTime")
    # (início da linha, passo, para dentro do bloco, para fora, rotação da lâmina)
    for (ini, pas, dentro, fora, rot) in (((-TAM / 2 + passo_b / 2, -TAM / 2, 0), (passo_b, 0, 0), (0, 0.012, 0),
                                            (0, -0.007, 0), (math.pi / 2, 0, 0)),
                                           ((TAM / 2, -TAM / 2 + passo_b / 2, 0), (0, passo_b, 0), (-0.012, 0, 0),
                                            (0.007, 0, 0), (math.pi / 2, 0, math.pi / 2))):
        linha_c = Nc.new("GeometryNodeMeshLine")
        linha_c.mode = 'OFFSET'
        linha_c.inputs["Count"].default_value = N_BORDA
        linha_c.inputs["Start Location"].default_value = ini
        linha_c.inputs["Offset"].default_value = pas
        pts_c = Nc.new("GeometryNodeMeshToPoints")
        Lc.new(linha_c.outputs["Mesh"], pts_c.inputs["Mesh"])
        # altura do terreno logo para dentro da borda (raio de cima para baixo)
        pos_c = Nc.new("GeometryNodeInputPosition")
        orig = Nc.new("ShaderNodeVectorMath")
        orig.operation = 'ADD'
        Lc.new(pos_c.outputs[0], orig.inputs[0])
        orig.inputs[1].default_value = (dentro[0], dentro[1], 4.0)
        ray = Nc.new("GeometryNodeRaycast")
        Lc.new(info_t.outputs["Geometry"], ray.inputs["Target Geometry"])
        Lc.new(orig.outputs[0], ray.inputs["Source Position"])
        ray.inputs["Ray Direction"].default_value = (0, 0, -1)
        ray.inputs["Ray Length"].default_value = 10.0
        sep_h = Nc.new("ShaderNodeSeparateXYZ")
        Lc.new(ray.outputs["Hit Position"], sep_h.inputs[0])
        seco = Nc.new("FunctionNodeCompare")              # terreno acima da água = sem cachoeira
        seco.data_type = 'FLOAT'
        seco.operation = 'GREATER_THAN'
        Lc.new(sep_h.outputs["Z"], seco.inputs[0])
        seco.inputs[1].default_value = NIVEL - 0.005
        dele_c = Nc.new("GeometryNodeDeleteGeometry")
        dele_c.domain = 'POINT'
        Lc.new(pts_c.outputs[0], dele_c.inputs["Geometry"])
        Lc.new(seco.outputs[0], dele_c.inputs["Selection"])
        # lâmina de água descendo a parede
        lam = Nc.new("GeometryNodeMeshGrid")
        lam.inputs["Size X"].default_value = passo_b * 1.08
        lam.inputs["Size Y"].default_value = H_C
        lam.inputs["Vertices X"].default_value = 2
        lam.inputs["Vertices Y"].default_value = 2
        tr_l = Nc.new("GeometryNodeTransform")
        Lc.new(lam.outputs["Mesh"], tr_l.inputs["Geometry"])
        tr_l.inputs["Rotation"].default_value = rot
        tr_l.inputs["Translation"].default_value = (fora[0], fora[1], NIVEL - H_C / 2)
        inst_l = Nc.new("GeometryNodeInstanceOnPoints")
        Lc.new(dele_c.outputs[0], inst_l.inputs["Points"])
        Lc.new(tr_l.outputs[0], inst_l.inputs["Instance"])
        real_l = Nc.new("GeometryNodeRealizeInstances")
        Lc.new(inst_l.outputs[0], real_l.inputs[0])
        sm_l = Nc.new("GeometryNodeSetMaterial")
        Lc.new(real_l.outputs[0], sm_l.inputs["Geometry"])
        sm_l.inputs["Material"].default_value = m_cach
        Lc.new(sm_l.outputs[0], junta_c.inputs[0])
        # espuma fervendo no pé da cachoeira (sorteio muda a cada quadro)
        bolha = Nc.new("GeometryNodeMeshIcoSphere")
        bolha.inputs["Radius"].default_value = 1.0
        bolha.inputs["Subdivisions"].default_value = 1
        tr_b = Nc.new("GeometryNodeTransform")
        Lc.new(bolha.outputs["Mesh"], tr_b.inputs["Geometry"])
        tr_b.inputs["Translation"].default_value = (fora[0] * 5, fora[1] * 5, 0.0)
        inst_b = Nc.new("GeometryNodeInstanceOnPoints")
        Lc.new(dele_c.outputs[0], inst_b.inputs["Points"])
        Lc.new(tr_b.outputs[0], inst_b.inputs["Instance"])
        rv_b = Nc.new("FunctionNodeRandomValue")
        rv_b.data_type = 'FLOAT'
        ent_b = [s for s in rv_b.inputs if s.type == 'VALUE' and s.name in ("Min", "Max")]
        ent_b[0].default_value, ent_b[1].default_value = 0.02, 0.06
        Lc.new(tempo_c.outputs["Frame"], rv_b.inputs["Seed"])
        Lc.new(next(s for s in rv_b.outputs if s.type == 'VALUE'), inst_b.inputs["Scale"])
        real_b = Nc.new("GeometryNodeRealizeInstances")
        Lc.new(inst_b.outputs[0], real_b.inputs[0])
        desce_b = Nc.new("GeometryNodeTransform")
        Lc.new(real_b.outputs[0], desce_b.inputs["Geometry"])
        desce_b.inputs["Translation"].default_value = (0, 0, FUNDO + 0.015)
        sm_b = Nc.new("GeometryNodeSetMaterial")
        Lc.new(desce_b.outputs[0], sm_b.inputs["Geometry"])
        sm_b.inputs["Material"].default_value = m_espuma
        Lc.new(sm_b.outputs[0], junta_c.inputs[0])
    Lc.new(junta_c.outputs[0], go_c.inputs[0])
    cach = bpy.data.objects.new("Cachoeiras", bpy.data.meshes.new("Cachoeiras"))
    _col_sc = COL_CONTORNO
    if _col_sc.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(_col_sc)
    _col_sc.objects.link(cach)                      # sem contorno entre as faixas da lâmina
    cach.modifiers.new("Cachoeira", 'NODES').node_group = gc
    cach.visible_shadow = False

# ---------------------------------------------------------------------
# máquina embaixo do bloco
# ---------------------------------------------------------------------
def caixa(nome, loc, dims, mat, bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(size=1, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = nome
    o.scale = dims
    bpy.ops.object.transform_apply(scale=True)
    o.data.materials.append(mat)
    if bevel:
        bv = o.modifiers.new("Bevel", 'BEVEL')
        bv.width = bevel
        bv.segments = 2
    return o

def cil(nome, loc, r, hgt, mat, verts=16, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=verts, radius=r, depth=hgt, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = nome
    o.data.materials.append(mat)
    return o

# fundo liso: só um "chão" de cor clara, para o bloco apoiar e receber a sombra
ZC = FUNDO
bpy.ops.mesh.primitive_plane_add(size=200, location=(0, 0, ZC))
chao = bpy.context.active_object
chao.name = "Fundo"
chao.data.materials.append(m_chao)

# ---------------------------------------------------------------------
# navezinha voando por cima
# ---------------------------------------------------------------------
# A nave aponta para -X no próprio eixo (o voo lá embaixo gira ela).
m_casco, _, _ = novo_mat("NaveCasco", "#e3e9ea", rough=0.35)
m_detalhe, _, _ = novo_mat("NaveDetalhe", "#f09a4a", rough=0.4)
m_painel, _, _ = novo_mat("NavePainel", "#3a4a5c", rough=0.5)
m_vidro, _, _ = novo_mat("NaveVidro", "#1f6f8b", rough=0.05, emit=0.6)
m_chama, _, _ = novo_mat("NaveChama", "#5fe8ff", emit=4.0)
m_luzv, _, _ = novo_mat("LuzVermelha", "#ff3b5c", emit=10.0)
m_luzver, _, _ = novo_mat("LuzVerde", "#5bff9b", emit=10.0)

def construir_nave(nome, m_casco, m_detalhe, m_painel, m_vidro, m_chama, m_luzv, m_luzver):
    bpy.ops.object.empty_add(type='PLAIN_AXES', location=(0, 0, 0))
    nave = bpy.context.active_object
    nave.name = nome
    partes = []

    def peca(o):
        partes.append(o)
        return o

    def perfil_loft(nome, secoes, mat, lados=8, achatar_baixo=0.55):
        """Casco 'loft': secoes = [(x, meia_largura, meia_altura, z_centro), ...]."""
        verts, faces = [], []
        for (x, w, h, zc) in secoes:
            for k in range(lados):
                a = 2 * math.pi * k / lados + math.pi / lados
                y, z = math.cos(a) * w, math.sin(a) * h
                if z < 0:
                    z *= achatar_baixo
                verts.append((x, y, zc + z))
        n = len(secoes)
        for i in range(n - 1):
            for k in range(lados):
                a0, a1 = i * lados + k, i * lados + (k + 1) % lados
                faces.append((a0, a1, a1 + lados, a0 + lados))
        faces.append(tuple(range(lados - 1, -1, -1)))
        faces.append(tuple((n - 1) * lados + k for k in range(lados)))
        me = bpy.data.meshes.new(nome)
        me.from_pydata(verts, [], faces)
        me.update()
        o = bpy.data.objects.new(nome, me)
        bpy.context.scene.collection.objects.link(o)
        o.data.materials.append(mat)
        return peca(o)

    def placa(nome, pontos_xy, espessura, z, mat, diedro=0.0):
        """Placa fina (asa, aleta) a partir de um contorno em X/Y."""
        verts = []
        for sz in (-espessura / 2, espessura / 2):
            for (x, y) in pontos_xy:
                verts.append((x, y, z + sz + abs(y) * diedro))
        n = len(pontos_xy)
        faces = [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n))]
        for k in range(n):
            k2 = (k + 1) % n
            faces.append((k, k2, n + k2, n + k))
        me = bpy.data.meshes.new(nome)
        me.from_pydata(verts, [], faces)
        me.update()
        o = bpy.data.objects.new(nome, me)
        bpy.context.scene.collection.objects.link(o)
        o.data.materials.append(mat)
        return peca(o)

    # fuselagem: bico fino -> corpo -> traseira
    perfil_loft(nome + "_Fuselagem", [
        (-0.34, 0.004, 0.004, 0.0),
        (-0.28, 0.03, 0.022, 0.0),
        (-0.18, 0.06, 0.045, 0.005),
        (-0.05, 0.08, 0.06, 0.01),
        (0.10, 0.085, 0.058, 0.01),
        (0.22, 0.07, 0.05, 0.008),
        (0.27, 0.05, 0.035, 0.005),
    ], m_casco)
    # faixa laranja no dorso
    perfil_loft(nome + "_Faixa", [
        (-0.27, 0.012, 0.004, 0.024),
        (-0.15, 0.02, 0.005, 0.05),
        (0.05, 0.022, 0.005, 0.068),
        (0.2, 0.02, 0.005, 0.06),
    ], m_detalhe, lados=6)
    # cabine de vidro
    bpy.ops.mesh.primitive_uv_sphere_add(segments=16, ring_count=8, radius=0.05, location=(-0.12, 0, 0.045))
    cab = peca(bpy.context.active_object)
    cab.name = nome + "_Cabine"
    cab.scale = (1.9, 0.75, 0.6)
    cab.data.materials.append(m_vidro)
    bpy.ops.object.shade_smooth()
    # asas em flecha (com leve diedro)
    for lado in (-1, 1):
        placa(f"{nome}_Asa{lado}", [(-0.06, lado * 0.06), (0.17, lado * 0.06), (0.24, lado * 0.36),
                                   (0.16, lado * 0.38)][::lado], 0.018, -0.005, m_casco, diedro=0.06)
        placa(f"{nome}_AsaFaixa{lado}", [(0.1, lado * 0.2), (0.2, lado * 0.2), (0.235, lado * 0.33),
                                        (0.17, lado * 0.345)][::lado], 0.02, -0.005, m_detalhe, diedro=0.06)
        # canards (asinhas da frente)
        placa(f"{nome}_Canard{lado}", [(-0.22, lado * 0.03), (-0.14, lado * 0.04), (-0.12, lado * 0.12),
                                      (-0.16, lado * 0.12)][::lado], 0.01, 0.0, m_casco, diedro=0.1)
        # pontas das asas com luz de navegação
        peca(cil(f"{nome}_Ponta{lado}", (0.18, lado * 0.385, 0.018), 0.012, 0.12, m_painel, 8,
                 rot=(0, math.pi / 2, 0)))
        bpy.ops.mesh.primitive_uv_sphere_add(radius=0.012, location=(0.12, lado * 0.385, 0.018))
        lz = peca(bpy.context.active_object)
        lz.data.materials.append(m_luzv if lado < 0 else m_luzver)
        # motores (nacelas) com anel e escape brilhante
        yy = lado * 0.115
        peca(cil(f"{nome}_Nacela{lado}", (0.17, yy, -0.012), 0.042, 0.22, m_painel, 14,
                 rot=(0, math.pi / 2, 0)))
        peca(cil(f"{nome}_Entrada{lado}", (0.055, yy, -0.012), 0.047, 0.03, m_casco, 14,
                 rot=(0, math.pi / 2, 0)))
        peca(cil(f"{nome}_Anel{lado}", (0.27, yy, -0.012), 0.046, 0.025, m_detalhe, 14,
                 rot=(0, math.pi / 2, 0)))
        peca(cil(f"{nome}_Escape{lado}", (0.285, yy, -0.012), 0.034, 0.01, m_chama, 14,
                 rot=(0, math.pi / 2, 0)))
        bpy.ops.mesh.primitive_cone_add(vertices=12, radius1=0.026, radius2=0.0, depth=0.14,
                                        location=(0.36, yy, -0.012), rotation=(0, math.pi / 2, 0))
        ch = peca(bpy.context.active_object)
        ch.name = f"{nome}_Chama{lado}"
        ch.data.materials.append(m_chama)
        # chama tremendo (último quadro-chave = primeiro, para emendar no loop)
        e0 = None
        for f in range(1, FRAMES + 1, 3):
            e = random.uniform(0.75, 1.25) * (1.0 + 0.65 * math.sin(OMEGA * (f-1)*3)**2) if CONFIG["cinematic"] else random.uniform(0.75, 1.25)
            e0 = e if e0 is None else e0
            ch.scale = (1.0, 1.0, e)
            ch.keyframe_insert("scale", frame=f)
        ch.scale = (1.0, 1.0, e0)
        ch.keyframe_insert("scale", frame=FRAMES + 1)
        # aletas da cauda inclinadas pra fora
        fin = placa(f"{nome}_Aleta{lado}", [(0.1, 0.0), (0.24, 0.0), (0.27, 0.13), (0.21, 0.13)], 0.012,
                    0.0, m_casco)
        # placa foi feita em X/Y; gira para ficar em pé e inclina pra fora
        fin.rotation_euler = (lado * math.radians(90 - 20), 0, 0)
        fin.location = (0, lado * 0.045, 0.04)
    # canhõezinhos sob o bico
    for lado in (-1, 1):
        peca(cil(f"{nome}_Canhao{lado}", (-0.17, lado * 0.045, -0.03), 0.008, 0.14, m_painel, 8,
                 rot=(0, math.pi / 2, 0)))
    # painel escuro embaixo
    perfil_loft(nome + "_Barriga", [(-0.12, 0.04, 0.012, -0.03), (0.15, 0.05, 0.012, -0.03)], m_painel, lados=6)

    for p in partes:
        p.parent = nave
        for poly in p.data.polygons:
            poly.use_smooth = False
    cab.data.polygons.foreach_set("use_smooth", [True] * len(cab.data.polygons))
    nave.scale = (1.7, 1.7, 1.7)
    return nave

nave = construir_nave("Nave", m_casco, m_detalhe, m_painel, m_vidro, m_chama, m_luzv, m_luzver)
NAVE_POSE = {}   # quadro -> (posição, rotação) da nave, usado para saber de onde saem os tiros

# (entrada, disparo, acerto) em quadros. Cada linha = um inimigo abatido.
COMBATES = [tuple(q + i * (FRAMES - 480) // 3 for q in (fe, ft, fh)) for i, (fe, ft, fh) in enumerate([(15, 92, 116), (175, 252, 276), (335, 412, 436)])] if CONFIG["combat"] else []   # 1 abate a cada ~5 s
INIM_Y = 1.0           # posição do inimigo (bem à frente da nave)
QUEDA = 38             # quadros caindo até bater no chão
SOLTURA = 4            # quadros que o míssil cai do suporte antes de acender o motor
ATRASO_COPIA = 10      # quadros que a minha nave demora para repetir a manobra do inimigo

def manobra(f):
    """Fuga do inimigo durante a perseguição: (desvio lateral, desvio de altura).
    Zigue-zague dentro do cânion + um rasante perto do chão. Zero fora dos combates."""
    for idx, (fe, ft, fh) in enumerate(COMBATES):
        a, b = fe + 34, fh
        if a < f < b:
            t = (f - a) / (b - a)
            env = math.sin(math.pi * t) ** 2
            lado = 1 if idx % 2 == 0 else -1
            dx = lado * 0.16 * math.sin(2 * math.pi * 1.5 * t) * env
            dz = -0.12 * math.exp(-((t - 0.38) / 0.11) ** 2)        # rasante
            if CONFIG["cinematic"]:
                dx = lado * (0.20 + 0.06 * idx) * math.sin(2 * math.pi * (1 + idx * 0.5) * t) * env
                dz = (0.16 * math.sin(2 * math.pi * t) if idx == 1 else -0.15 * math.sin(math.pi*t)) * env
            return dx, dz
    return 0.0, 0.0

def atitude(px, pz, f, ganho_roll, lim_roll, meia_asa, extra_ax=None):
    """Rumo, inclinação e arfagem a partir da trajetória (o chão anda VELOC por quadro).
    Inclina para dentro da curva; perto do chão a inclinação é limitada (a asa não raspa)."""
    vx = (px(f + 1) - px(f - 1)) / 2
    ax = px(f + 1) - 2 * px(f) + px(f - 1)
    vz = (pz(f + 1) - pz(f - 1)) / 2
    yaw = -math.pi / 2 - 0.7 * math.atan(vx / VELOC)
    roll = -ganho_roll * ax / VELOC ** 2
    if extra_ax is not None:
        roll += extra_ax(f)
    folga = max(0.0, pz(f) - 0.22)
    lim = min(lim_roll, math.asin(min(1.0, folga / meia_asa)))
    roll = max(-lim, min(lim, roll))
    pitch = max(-0.6, min(0.6, -math.atan(vz / VELOC)))
    return roll, pitch, yaw

# voo: a nave segue o cânion; como o terreno rola, ela "anda pra frente"
# e desvia (vai pro lado e inclina) quando o cânion faz curva.
# Na perseguição ela repete as manobras do inimigo, um pouco atrasada e mais contida.
def nave_x(f):
    return curva_canion(NAVE_Y + VELOC * (f - 1)) + 0.55 * manobra(f - ATRASO_COPIA)[0]

def nave_z(f):
    return (NAVE_Z + 0.05 * math.sin(2 * OMEGA * f) + 0.015 * math.sin(7 * OMEGA * f)
            + 0.4 * manobra(f - ATRASO_COPIA)[1])

def nave_x_manobra(f):
    return 0.55 * manobra(f - ATRASO_COPIA)[0]

for f in range(1, FRAMES + 1):
    cy = NAVE_Y + VELOC * (f - 1)
    g2 = (curva_deriv(cy + 0.01) - curva_deriv(cy - 0.01)) / 0.02
    x, z = nave_x(f), nave_z(f)
    # inclinação: discreta nas curvas do cânion, forte nas manobras
    roll, pitch, yaw = atitude(nave_x_manobra, nave_z, f, 1.0, 0.45, 0.66,
                               extra_ax=lambda q: -0.18 * g2)
    pitch += -0.04 * math.cos(2 * OMEGA * f)
    nave.location = (x, NAVE_Y, z)
    nave.rotation_euler = (roll, pitch, yaw - 0.7 * math.atan(curva_deriv(cy)))
    NAVE_POSE[f] = ((x, NAVE_Y, z), tuple(nave.rotation_euler))
    nave.keyframe_insert("location", frame=f)
    nave.keyframe_insert("rotation_euler", frame=f)


# ---------------------------------------------------------------------
# COMBATE: jatos inimigos, míssil, explosão, queda e destroços pegando fogo
# ---------------------------------------------------------------------
from mathutils import Vector, Euler

prefs =bpy.context.preferences.edit
interp_antiga = prefs.keyframe_new_interpolation_type
prefs.keyframe_new_interpolation_type = 'LINEAR'

m_ini_casco, _, _ = novo_mat("InimigoCasco", "#3b3f4a", rough=0.4)
m_ini_det, _, _ = novo_mat("InimigoDetalhe", "#d7263d", rough=0.4)
m_ini_vidro, _, _ = novo_mat("InimigoVidro", "#ffb000", rough=0.05, emit=0.8)
m_ini_chama, _, _ = novo_mat("InimigoChama", "#ff7a2f", emit=4.0)
m_fogo, _, _ = novo_mat("Fogo", "#ff7a1a", emit=12.0)
m_fogo2, _, _ = novo_mat("FogoClaro", "#ffd66b", emit=16.0)
m_fumaca, _, _ = novo_mat("Fumaca", "#5b5560", rough=1.0)
m_fumaca2, _, _ = novo_mat("FumacaClara", "#b9b2b8", rough=1.0)
m_missil, _, _ = novo_mat("Missil", "#d9dde0", rough=0.3)
m_flash, _, _ = novo_mat("Flash", "#fff6dd", emit=25.0)
m_missil_p, _, _ = novo_mat("MissilPonta", "#d7263d", rough=0.3)
m_tracante, _, _ = novo_mat("Tracante", "#ffe27a", emit=20.0)          # minhas balas (amarelas)
NAO_ESTILIZAR_EXTRA = {"Fogo", "FogoClaro", "InimigoChama", "InimigoVidro", "Flash",
                       "Tracante"}

def pos_nave(f):
    return Vector((nave_x(f), NAVE_Y, nave_z(f)))

def pos_inimigo(f, entrada):
    """Voo do inimigo à frente: segue o cânion (desvia das montanhas) e foge em zigue-zague."""
    T = VELOC * (f - 1)
    yy = INIM_Y + 0.12 * math.sin(f * 0.05)
    dx, dz = manobra(f)
    x = curva_canion(yy + T) + 0.06 * math.sin(f * 0.09) + dx
    z = NAVE_Z + 0.08 + 0.06 * math.sin(f * 0.07) + dz
    if f < entrada + 30:                                   # mergulha do céu para a cena
        t = max(0.0, (f - entrada) / 30.0)
        t = 1 - (1 - t) ** 3
        z = 3.2 + (z - 3.2) * t
    return Vector((x, yy, z))

def rot_inimigo(f, entrada):
    """Atitude do inimigo tirada da própria trajetória: inclina forte nas fugas."""
    p = lambda q: pos_inimigo(q, entrada)
    # posição relativa ao chão: y do inimigo varia, então mede a curva no referencial do caça
    roll, pitch, yaw = atitude(lambda q: p(q).x - curva_canion(p(f).y + VELOC * (q - 1)),
                               lambda q: p(q).z, f, 0.9, 0.95, 0.58)
    yaw -= 0.7 * math.atan(curva_deriv(p(f).y + VELOC * (f - 1)))
    return roll, pitch, yaw

def rumo(f, yy):
    T = VELOC * (f - 1)
    return -math.pi / 2 - 0.7 * math.atan(curva_deriv(yy + T))

# malhas compartilhadas para as partículas (leve)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1.0)
_bola = bpy.context.active_object
MALHA_BOLA = _bola.data
bpy.data.objects.remove(_bola)

bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0)
_bola2 = bpy.context.active_object
for _p in _bola2.data.polygons:
    _p.use_smooth = True
MALHA_BOLA_LISA = _bola2.data                 # mais redonda: nuvens de poeira, cinza e neve
bpy.data.objects.remove(_bola2)

_CACHE_MALHAS = {}
def malha_compartilhada(base, mat):
    """Uma malha por geometria e material; animacao continua por objeto."""
    chave = (base.as_pointer(), mat.as_pointer())
    if chave not in _CACHE_MALHAS:
        me = base.copy()
        me.materials.clear()
        me.materials.append(mat)
        _CACHE_MALHAS[chave] = me
    return _CACHE_MALHAS[chave]


def particula(mat, nasc, morte, p0, p1, r0, r1, rpico=None, _copia=False, malha=None):
    """Bolinha que nasce, cresce/encolhe e se move linearmente de p0 a p1.
    Loop: se passar do último quadro, uma cópia continua no começo do vídeo."""
    if nasc > FRAMES:
        return particula(mat, nasc - FRAMES, morte - FRAMES, p0, p1, r0, r1, rpico, True, malha)
    if morte + 1 > FRAMES and not _copia:
        particula(mat, nasc - FRAMES, morte - FRAMES, p0, p1, r0, r1, rpico, True, malha)
    me = malha_compartilhada(malha or MALHA_BOLA, mat)
    o = bpy.data.objects.new("Particula", me)
    bpy.context.scene.collection.objects.link(o)
    def chave(f, pos, r):
        o.location = pos
        o.scale = (r, r, r)
        o.keyframe_insert("location", frame=f)
        o.keyframe_insert("scale", frame=f)
    chave(nasc - 1, p0, 0.0)
    chave(nasc, p0, r0)
    if rpico is not None:
        meio = (nasc + morte) // 2
        chave(meio, p0.lerp(p1, 0.5), rpico)
    chave(morte, p1, r1)
    chave(morte + 1, p1, 0.0)
    return o

# ---- metralhadora: balas traçantes (risquinhos brilhantes) ----------------
def _malha_tracante(nome, mat):
    bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.016, depth=0.34,
                                        rotation=(math.pi / 2, 0, 0))     # deitado no eixo Y
    o = bpy.context.active_object
    bpy.ops.object.transform_apply(rotation=True)
    me = o.data
    me.name = nome
    me.materials.append(mat)
    bpy.data.objects.remove(o)
    return me

MALHA_TR_MINHA = _malha_tracante("Tracante", m_tracante)

def tracante(malha, f0, p0, p1, vida):
    """Bala que sai de p0 no quadro f0 e chega em p1 em 'vida' quadros, apontando no rumo."""
    o = bpy.data.objects.new("Bala", malha)
    bpy.context.scene.collection.objects.link(o)
    o.rotation_euler = (p1 - p0).to_track_quat('Y', 'Z').to_euler()
    for f, pos, e in ((f0 - 1, p0, 0.0), (f0, p0, 1.0), (f0 + vida, p1, 1.0), (f0 + vida + 1, p1, 0.0)):
        o.location = pos
        o.scale = (e, e, e)
        o.keyframe_insert("location", frame=f)
        o.keyframe_insert("scale", frame=f)
    return o

def no_mundo(loc, rot, esc, local):
    """Ponto 'local' de um objeto (posição, rotação, escala) em coordenadas do mundo."""
    return Vector(loc) + Euler(rot).to_matrix() @ (Vector(local) * esc)

def com_chao(p, f0, f1, subida=0.0):
    """Posição final de algo parado no ar/chão (o chão anda -Y com o terreno)."""
    return Vector((p.x, p.y - VELOC * (f1 - f0), p.z + subida))

IMPACTOS = []   # (quadro, posição, força) -> flash de luz + tremor de câmera
SONS = []       # eventos sonoros: (tipo, quadros..., x) -> usados para gerar o áudio

def clarao(centro, f, forca):
    """Flash: luz laranja forte por poucos quadros + bola branca que estoura."""
    bpy.ops.object.light_add(type='POINT', location=centro)
    luz = bpy.context.active_object
    luz.name = "Clarao"
    luz.data.color = hexrgb("#ffb35c")
    luz.data.shadow_soft_size = 0.3
    for ff, e in ((f - 1, 0), (f, 900 * forca), (f + 2, 500 * forca), (f + 6, 120 * forca), (f + 10, 0)):
        luz.data.energy = e
        luz.data.keyframe_insert("energy", frame=ff)
    particula(m_flash, f, f + 4, centro, centro, 0.1 * forca, 0.05, rpico=0.32 * forca)
    IMPACTOS.append((f, forca))
    SONS.append(('explosao', f, forca, centro.x))

def explosao(centro, f, tamanho=1.0, n_fogo=9, n_fum=7):
    for k in range(n_fogo):
        d = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(-0.4, 1))) * 0.12 * tamanho
        vida = random.randint(8, 14)
        particula(random.choice([m_fogo, m_fogo2]), f + random.randint(0, 3), f + vida,
                  centro + d * 0.3, com_chao(centro + d * 1.6, f, f + vida),
                  0.02 * tamanho, 0.0, rpico=random.uniform(0.07, 0.13) * tamanho)
    for k in range(n_fum):
        d = Vector((random.uniform(-1, 1), random.uniform(-1, 1), random.uniform(0, 1))) * 0.1 * tamanho
        vida = random.randint(22, 36)
        particula(random.choice([m_fumaca, m_fumaca2]), f + 3 + random.randint(0, 4), f + vida,
                  centro + d, com_chao(centro + d * 2.0, f, f + vida, 0.35 * tamanho),
                  0.03 * tamanho, 0.02, rpico=random.uniform(0.08, 0.14) * tamanho)

# ---- onda de choque: anel claro que se abre rápido em volta da explosão
col_sem_contorno = COL_CONTORNO
if col_sem_contorno.name not in bpy.context.scene.collection.children:
    bpy.context.scene.collection.children.link(col_sem_contorno)
m_onda, _, _ = novo_mat("Onda", "#fff3d6", emit=6.0)
NAO_ESTILIZAR_EXTRA.add("Onda")
bpy.ops.mesh.primitive_torus_add(major_radius=1.0, minor_radius=0.035, major_segments=40, minor_segments=6)
_anel = bpy.context.active_object
MALHA_ANEL = _anel.data
MALHA_ANEL.materials.append(m_onda)
bpy.data.objects.remove(_anel)

def onda_choque(centro, f, forca=1.0):
    o = bpy.data.objects.new("OndaChoque", MALHA_ANEL)
    col_sem_contorno.objects.link(o)
    o.visible_shadow = False
    for ff, r, achata in ((f - 1, 0.0, 1.0), (f, 0.06, 1.0), (f + 4, 0.55 * forca, 0.8),
                          (f + 8, 0.85 * forca, 0.25), (f + 9, 0.0, 0.0)):
        o.location = com_chao(centro, f, max(f, ff))      # o anel do chão anda com o terreno
        o.scale = (r, r, r * achata)
        o.keyframe_insert("location", frame=ff)
        o.keyframe_insert("scale", frame=ff)

# ---- estilhaços: pedaços do jato voando, caindo no chão e indo embora com o terreno
bpy.ops.mesh.primitive_cube_add(size=1.0)
_cubo = bpy.context.active_object
MALHA_CUBO = _cubo.data
bpy.data.objects.remove(_cubo)

def estilhacos(centro, f0, n=7):
    rng_e = random.Random(f0)
    for k in range(n):
        me = malha_compartilhada(MALHA_CUBO, rng_e.choice([m_ini_casco, m_ini_casco, m_ini_det, m_metal]))
        o = bpy.data.objects.new("Estilhaco", me)
        bpy.context.scene.collection.objects.link(o)
        tam = rng_e.uniform(0.025, 0.05)
        dims = (tam * rng_e.uniform(1.0, 2.2), tam * rng_e.uniform(0.6, 1.4), tam * rng_e.uniform(0.25, 0.6))
        p = Vector(centro)
        v = Vector((rng_e.uniform(-0.05, 0.05), rng_e.uniform(-0.03, 0.04), rng_e.uniform(0.015, 0.055)))
        giro = Vector((rng_e.uniform(-0.5, 0.5), rng_e.uniform(-0.5, 0.5), rng_e.uniform(-0.3, 0.3)))
        rot = Vector((0, 0, 0))
        o.scale = (0, 0, 0)
        o.keyframe_insert("scale", frame=f0 - 1)
        f, no_chao = f0, 0
        while f <= FRAMES:
            if no_chao == 0:
                v.z -= 0.0045                              # gravidade
                p += v
                rot += giro
                if f % 3 == 0:
                    particula(m_fumaca, f, f + 14, p.copy(), com_chao(p, f, f + 14, 0.08), 0.015, 0.0,
                              rpico=0.03)
                if p.z <= 0.03:
                    p.z = 0.03
                    no_chao = 1
            else:
                p.y -= VELOC                               # parado no chão que rola
                no_chao += 1
            o.location = p
            o.rotation_euler = rot
            esc = 1.0 if no_chao < 18 else max(0.0, 1 - (no_chao - 18) / 8)
            o.scale = tuple(d * esc for d in dims)
            o.keyframe_insert("location", frame=f)
            o.keyframe_insert("rotation_euler", frame=f)
            o.keyframe_insert("scale", frame=f)
            if esc <= 0.0 or p.y < -TAM / 2 + 0.1 or abs(p.x) > TAM / 2 - 0.1:
                break
            f += 1
        o.scale = (0, 0, 0)
        o.keyframe_insert("scale", frame=min(f + 1, FRAMES + 1))

# míssil (um modelo reaproveitado nos dois disparos)
bpy.ops.object.empty_add(type='PLAIN_AXES')
missil = bpy.context.active_object
missil.name = "Missil"
corpo_m = cil("Missil_Corpo", (0, 0, 0), 0.012, 0.14, m_missil, 10, rot=(math.pi / 2, 0, 0))
bpy.ops.mesh.primitive_cone_add(vertices=10, radius1=0.012, depth=0.04, location=(0, 0.09, 0),
                                rotation=(-math.pi / 2, 0, 0))
ponta = bpy.context.active_object
ponta.data.materials.append(m_missil_p)
fogo_m = cil("Missil_Fogo", (0, -0.08, 0), 0.01, 0.03, m_fogo2, 8, rot=(math.pi / 2, 0, 0))
for o in (corpo_m, ponta, fogo_m):
    o.parent = missil
missil.scale = (2.6, 2.6, 2.6)
missil.rotation_mode = 'QUATERNION'      # sem "pulos" de rotação entre quadros

def esconder(o, f):
    o.scale = (0, 0, 0)
    o.keyframe_insert("scale", frame=f)

def mostrar(o, f, esc):
    o.scale = (esc, esc, esc)
    o.keyframe_insert("scale", frame=f)

esconder(missil, 1)

for idx, (f_ent, f_tiro, f_hit) in enumerate(COMBATES):
    inim = construir_nave(f"Inimigo{idx + 1}", m_ini_casco, m_ini_det, m_metal, m_ini_vidro,
                          m_ini_chama, m_luzv, m_luzver)
    ESC = 1.5
    esconder(inim, 1)
    esconder(inim, f_ent - 1)
    SONS.append(('mergulho', f_ent, pos_inimigo(f_ent + 20, f_ent).x))
    SONS.append(('missil', f_tiro + SOLTURA, f_hit, pos_nave(f_tiro).x, pos_inimigo(f_hit, f_ent).x))
    SONS.append(('queda', f_hit, f_hit + QUEDA, pos_inimigo(f_hit, f_ent).x))
    # --- perseguição
    for f in range(f_ent, f_hit + 1):
        p = pos_inimigo(f, f_ent)
        inim.location = p
        inim.rotation_euler = rot_inimigo(f, f_ent)
        inim.keyframe_insert("location", frame=f)
        inim.keyframe_insert("rotation_euler", frame=f)
        mostrar(inim, f, ESC)
    # --- metralhadora (só a minha nave atira) antes do míssil
    c = f_ent + 32                                   # inimigo já chegou
    minhas = [(c + 5, c + 13), (c + 23, c + 31)] if METRALHADORA else []
    for (a, b_) in minhas:
        for k, f in enumerate(range(a, b_ + 1, 2)):
            loc, rot = NAVE_POSE[f]
            p0 = no_mundo(loc, rot, 1.7, (-0.25, 0.045 if k % 2 else -0.045, -0.03))
            vida = 6
            alvo = pos_inimigo(f + vida, f_ent)
            if random.random() < 0.5:                # acerta: faísca no inimigo
                p1 = alvo + Vector((random.uniform(-0.03, 0.03), random.uniform(-0.03, 0.03), 0.0))
                tracante(MALHA_TR_MINHA, f, p0, p1, vida)
                faisca = p1 + Vector((random.uniform(-0.08, 0.08), random.uniform(-0.08, 0.08),
                                      random.uniform(0.0, 0.08)))
                particula(m_fogo2, f + vida, f + vida + 3, p1, faisca, 0.02, 0.0, rpico=0.045)
            else:                                    # erra: passa raspando e segue
                desvio = Vector((random.uniform(-0.2, 0.2), random.uniform(-0.05, 0.05),
                                 random.uniform(-0.08, 0.15)))
                p1 = p0 + (alvo + desvio - p0) * 1.6
                tracante(MALHA_TR_MINHA, f, p0, p1, int(vida * 1.6))
            particula(m_fogo2, f, f + 1, p0, p0, 0.02, 0.0, rpico=0.035)   # clarão do cano
        SONS.append(('rajada', a, b_ + 1, p0.x))     # som de uma rajada inteira (brrrt)
    # --- míssil: solta do suporte sob a asa, acende o motor e faz uma curva suave até o alvo
    f_ign = f_tiro + SOLTURA                          # quadro em que o motor acende
    q_ant = None
    esconder(missil, f_tiro - 1)
    fogo_m.scale = (0, 0, 0)                          # motor apagado na soltura
    fogo_m.keyframe_insert("scale", frame=f_tiro - 1)
    fogo_m.keyframe_insert("scale", frame=f_ign - 1)
    fogo_m.scale = (1, 1, 1)
    fogo_m.keyframe_insert("scale", frame=f_ign)
    # fase 1: cai do suporte acompanhando a nave, nariz alinhado com o jato
    for k in range(SOLTURA + 1):
        f = f_tiro + k
        loc, rot = NAVE_POSE[f]
        p = no_mundo(loc, rot, 1.7, (0.02, 0.21, -0.07)) - Vector((0, 0, 0.07 * (k / SOLTURA) ** 2))
        direc = Euler(rot).to_matrix() @ Vector((-1.0, 0.0, 0.0))     # para onde o nariz do jato aponta
        q = direc.to_track_quat('Y', 'Z')
        if q_ant is not None:
            q.make_compatible(q_ant)
        missil.location = p
        missil.rotation_quaternion = q
        missil.keyframe_insert("location", frame=f)
        missil.keyframe_insert("rotation_quaternion", frame=f)
        mostrar(missil, f, 2.6)
        q_ant = q
    # fase 2: curva de Hermite (começa na direção do jato, termina no inimigo), acelerando
    P0 = Vector(missil.location)
    P1 = pos_inimigo(f_hit, f_ent)
    dist = (P1 - P0).length
    T0 = direc.normalized() * dist * 0.9
    T1 = (P1 - P0).normalized() * dist * 0.9
    particula(m_fumaca2, f_ign, f_ign + 14, P0.copy(), com_chao(P0, f_ign, f_ign + 14, 0.06), 0.04, 0.0,
              rpico=0.11)                                               # puff da ignição
    # arco: o míssil abre para um lado e sobe um pouco antes de fechar no alvo (rastro curvo)
    lado_arco = -1 if idx % 2 == 0 else 1
    plano = Vector((P1.x - P0.x, P1.y - P0.y, 0.0))
    lateral = Vector((-plano.y, plano.x, 0.0)).normalized() if plano.length > 1e-6 else Vector((1, 0, 0))
    ARCO = lateral * (0.3 * lado_arco) + Vector((0, 0, 0.14))
    for f in range(f_ign + 1, f_hit + 1):
        t = (f - f_ign) / (f_hit - f_ign)
        s = 0.4 * t + 0.6 * t * t                    # acelera (já sai com a velocidade do jato)
        h00, h10 = 2 * s ** 3 - 3 * s ** 2 + 1, s ** 3 - 2 * s ** 2 + s
        h01, h11 = -2 * s ** 3 + 3 * s ** 2, s ** 3 - s ** 2
        p = h00 * P0 + h10 * T0 + h01 * P1 + h11 * T1 + ARCO * math.sin(math.pi * s) ** 2
        d00, d10 = 6 * s ** 2 - 6 * s, 3 * s ** 2 - 4 * s + 1
        d01, d11 = -6 * s ** 2 + 6 * s, 3 * s ** 2 - 2 * s
        direc = (d00 * P0 + d10 * T0 + d01 * P1 + d11 * T1
                 + ARCO * (math.pi * math.sin(2 * math.pi * s)))        # tangente = rumo do míssil
        q = direc.to_track_quat('Y', 'Z')
        q.make_compatible(q_ant)
        missil.location = p
        missil.rotation_quaternion = q
        missil.keyframe_insert("location", frame=f)
        missil.keyframe_insert("rotation_quaternion", frame=f)
        mostrar(missil, f, 2.6)
        q_ant = q
        # rastro de fumaça (só com o motor aceso)
        particula(m_fumaca2, f, f + 18, p.copy(), com_chao(p, f, f + 18, 0.05), 0.025, 0.0, rpico=0.055)
    esconder(missil, f_hit + 1)
    # --- explosão no ar
    p_hit = pos_inimigo(f_hit, f_ent)
    explosao(p_hit, f_hit, tamanho=1.8, n_fogo=12, n_fum=8)
    clarao(p_hit, f_hit, 1.0)
    onda_choque(p_hit, f_hit, 1.0)
    estilhacos(p_hit, f_hit)
    # --- queda girando, soltando fumaça
    rot0 = rumo(f_hit, p_hit.y)
    gira = 0.0
    for k in range(1, QUEDA + 1):
        f = f_hit + k
        t = k / QUEDA
        yy = p_hit.y - 0.55 * VELOC * k
        x = curva_canion(yy + VELOC * (f - 1))
        z = p_hit.z - (p_hit.z - 0.04) * t * t
        gira += 0.22 * (1 - 0.5 * t)
        inim.location = (x, yy, z)
        inim.rotation_euler = (gira, 0.5 * t, rot0)
        inim.keyframe_insert("location", frame=f)
        inim.keyframe_insert("rotation_euler", frame=f)
        if k % 2 == 0:
            pf = Vector((x, yy, z))
            particula(random.choice([m_fumaca, m_fumaca2]), f, f + 26, pf, com_chao(pf, f, f + 26, 0.25),
                      0.03, 0.015, rpico=0.085)
            if k % 4 == 0:
                particula(m_fogo, f, f + 6, pf, com_chao(pf, f, f + 6), 0.03, 0.0, rpico=0.05)
    # --- impacto no chão
    f_chao = f_hit + QUEDA
    p_chao = Vector(inim.location)
    explosao(p_chao + Vector((0, 0, 0.05)), f_chao, tamanho=2.6, n_fogo=16, n_fum=12)
    clarao(p_chao + Vector((0, 0, 0.15)), f_chao, 1.6)
    onda_choque(p_chao + Vector((0, 0, 0.04)), f_chao, 1.5)
    SONS.append(('impacto', f_chao, p_chao.x))       # metal amassando + destroços
    # destroços parados no chão (andam junto com o terreno) e somem ao sair do bloco.
    # Loop: o que passar do último quadro continua no começo do vídeo.
    f = f_chao + 1
    while True:
        fk = f if f <= FRAMES else f - FRAMES
        yy = p_chao.y - VELOC * (f - f_chao)
        inim.location = (p_chao.x, yy, 0.02)
        inim.rotation_euler = (gira, 0.45, rot0)
        inim.keyframe_insert("location", frame=fk)
        inim.keyframe_insert("rotation_euler", frame=fk)
        if f > FRAMES:
            mostrar(inim, fk, ESC)
        # fogo e coluna de fumaça saindo dos destroços
        pd = Vector((p_chao.x, yy, 0.05))
        if f % 3 == 0:
            particula(random.choice([m_fogo, m_fogo2]), f, f + 6,
                      pd + Vector((random.uniform(-0.05, 0.05), random.uniform(-0.05, 0.05), 0)),
                      com_chao(pd, f, f + 6, 0.1), 0.03, 0.0, rpico=0.07)
        if f % 4 == 0:
            particula(random.choice([m_fumaca, m_fumaca2]), f, f + 34, pd.copy(),
                      com_chao(pd + Vector((0.06, 0, 0)), f, f + 34, 0.8), 0.04, 0.04, rpico=0.12)
        if yy < -TAM / 2 + 0.1:
            esconder(inim, fk + 1)
            SONS.append(('fogo', f_chao, f, p_chao.x))
            break
        f += 1

# ---------------------------------------------------------------------
# NUVENS: fofas, no alto, passando mais devagar que o chão (estão mais longe).
# Do lado da câmera elas se desfazem antes de passar na frente da nave.
# Em loop: cada nuvem anda exatamente uma "volta" de nuvem em FRAMES quadros.
# ---------------------------------------------------------------------
if NUVENS:
    m_nuvem, _, _ = novo_mat("Nuvem", "#ffffff", rough=1.0)
    m_nuvem.diffuse_color = rgba("#ffffff")
    VOLTA_N = TAM                                # as nuvens só existem sobre o bloco
    vel_n = max(1, round(FRAMES / 180)) * VOLTA_N / FRAMES   # nº inteiro de passagens por loop (~metade do chão)
    rng_n = random.Random(21)

    def malha_nuvem(nome):
        bmn = bmesh.new()
        bolhas = [((0, 0, 0), 0.48)]
        for _ in range(rng_n.randint(4, 6)):
            a = rng_n.uniform(0, 2 * math.pi)
            d = rng_n.uniform(0.35, 0.65)
            bolhas.append(((math.cos(a) * d, math.sin(a) * d * 0.7, rng_n.uniform(-0.05, 0.12)),
                           rng_n.uniform(0.26, 0.4)))
        from mathutils import Matrix
        for (c, r) in bolhas:
            bmesh.ops.create_icosphere(bmn, subdivisions=2, radius=r,
                                       matrix=Matrix.Translation(c))
        for v in bmn.verts:                      # base achatada, topo fofo
            if v.co.z < 0:
                v.co.z *= 0.35
        for fc in bmn.faces:
            fc.smooth = True
        me_n = bpy.data.meshes.new(nome)
        bmn.to_mesh(me_n)
        bmn.free()
        me_n.materials.append(m_nuvem)
        return me_n

    def suave(a, b, v):
        t = max(0.0, min(1.0, (v - a) / (b - a)))
        return t * t * (3 - 2 * t)

    # (faixa X, fase inicial em Y, altura, tamanho)
    # quantas nuvens cada bioma pede (0 = céu limpo, 1 = todas as nuvens)
    DENS_NUVEM = {"deserto": 0.12, "floresta": 0.75, "neve": 1.0, "vulcao": 0.4}

    def pesos_py(u):
        """Mesma divisão de biomas do terreno (pesos_bioma), calculada aqui em Python.
        Devolve {nome do bioma: peso}."""
        if NB == 1:
            return {ORDEM_BIOMAS[0]: 1.0}
        if not BIOMAS:
            return {nome: (1.0 if nome == "deserto" else 0.0) for nome in ORDEM_BIOMAS}
        ang = u * 2 * math.pi / VOLTA
        ss = [suave(LIM_A, LIM_B, 0.5 + 0.5 * math.cos(ang - 2 * math.pi * k / NB)) for k in range(NB)]
        tot = sum(ss) or 1.0
        return {nome: s / tot for nome, s in zip(ORDEM_BIOMAS, ss)}

    def densidade(u):
        w = pesos_py(u)
        return sum(w[nome] * DENS_NUVEM[nome] for nome in ORDEM_BIOMAS)

    def chuva_bioma(u):
        """Chove sobre a floresta (começa quando ela já está bem formada)."""
        return suave(0.35, 0.8, pesos_py(u).get("floresta", 0.0))

    # ---- chuva: Geometry Nodes que faz riscos caírem da nuvem até o chão, em loop
    m_chuva, _, _ = novo_mat("Chuva", "#8fc4ec", rough=0.5)
    col_sem_contorno = COL_CONTORNO
    if col_sem_contorno.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(col_sem_contorno)

    def grupo_chuva():
        g = bpy.data.node_groups.new("Chuva", 'GeometryNodeTree')
        g.interface.new_socket("Geometry", in_out='INPUT', socket_type='NodeSocketGeometry')
        g.interface.new_socket("Geometry", in_out='OUTPUT', socket_type='NodeSocketGeometry')
        for nome in ("Intensidade", "Topo", "Velocidade", "Largura X", "Largura Y"):
            g.interface.new_socket(nome, in_out='INPUT', socket_type='NodeSocketFloat')
        g.interface.new_socket("Semente", in_out='INPUT', socket_type='NodeSocketInt')
        Nn, Ll = g.nodes, g.links
        gi_ = Nn.new("NodeGroupInput")
        go_ = Nn.new("NodeGroupOutput")

        def mt(op, a, b):
            m = Nn.new("ShaderNodeMath")
            m.operation = op
            for k, v in enumerate((a, b)):
                if isinstance(v, (int, float)):
                    m.inputs[k].default_value = v
                else:
                    Ll.new(v, m.inputs[k])
            return m.outputs[0]

        def aleatorio(tipo, semente_extra):
            rv = Nn.new("FunctionNodeRandomValue")
            rv.data_type = tipo
            som = Nn.new("ShaderNodeMath")
            som.operation = 'ADD'
            Ll.new(gi_.outputs["Semente"], som.inputs[0])
            som.inputs[1].default_value = semente_extra
            Ll.new(som.outputs[0], rv.inputs["Seed"])
            return rv

        def faixa(rv, mn, mx):
            """Define Min/Max do Random Value pelo tipo do soquete (a ordem muda entre versões)."""
            tipo = 'VECTOR' if rv.data_type == 'FLOAT_VECTOR' else 'VALUE'
            ent = [s for s in rv.inputs if s.type == tipo and s.name in ("Min", "Max") and s.enabled]
            ent = ent or [s for s in rv.inputs if s.type == tipo and s.name in ("Min", "Max")]
            ent[0].default_value, ent[1].default_value = mn, mx

        def saida(rv):
            tipo = 'VECTOR' if rv.data_type == 'FLOAT_VECTOR' else 'VALUE'
            sa = [s for s in rv.outputs if s.type == tipo and s.enabled]
            return (sa or [s for s in rv.outputs if s.type == tipo])[0]

        N_GOTAS = 110
        pts = Nn.new("GeometryNodePoints")
        pts.inputs["Count"].default_value = N_GOTAS
        pts.inputs["Radius"].default_value = 0.01
        rxy = aleatorio('FLOAT_VECTOR', 0)
        faixa(rxy, (-1.0, -1.0, 0.0), (1.0, 1.0, 0.0))
        sxy = Nn.new("ShaderNodeSeparateXYZ")
        Ll.new(saida(rxy), sxy.inputs[0])
        fase = aleatorio('FLOAT', 1)
        faixa(fase, 0.0, 1.0)
        tempo_c = Nn.new("GeometryNodeInputSceneTime")
        altura_c = mt('ADD', gi_.outputs["Topo"], 0.05)
        queda = mt('FLOORED_MODULO', mt('ADD', mt('MULTIPLY', tempo_c.outputs["Frame"], gi_.outputs["Velocidade"]),
                                           mt('MULTIPLY', saida(fase), altura_c)), altura_c)
        pz = mt('SUBTRACT', gi_.outputs["Topo"], queda)
        comb = Nn.new("ShaderNodeCombineXYZ")
        Ll.new(mt('MULTIPLY', sxy.outputs["X"], gi_.outputs["Largura X"]), comb.inputs["X"])
        Ll.new(mt('MULTIPLY', sxy.outputs["Y"], gi_.outputs["Largura Y"]), comb.inputs["Y"])
        Ll.new(pz, comb.inputs["Z"])
        Ll.new(comb.outputs[0], pts.inputs["Position"])
        # intensidade: apaga as gotas cujo sorteio passa do valor pedido
        sorteio = aleatorio('FLOAT', 2)
        faixa(sorteio, 0.0, 1.0)
        cmp_ = Nn.new("FunctionNodeCompare")
        cmp_.data_type = 'FLOAT'
        cmp_.operation = 'GREATER_THAN'
        Ll.new(saida(sorteio), cmp_.inputs[0])
        Ll.new(gi_.outputs["Intensidade"], cmp_.inputs[1])
        dele = Nn.new("GeometryNodeDeleteGeometry")
        dele.domain = 'POINT'
        Ll.new(pts.outputs[0], dele.inputs["Geometry"])
        Ll.new(cmp_.outputs[0], dele.inputs["Selection"])
        risco = Nn.new("GeometryNodeMeshCylinder")
        risco.inputs["Vertices"].default_value = 4
        risco.inputs["Radius"].default_value = 0.008
        risco.inputs["Depth"].default_value = 0.24
        inst = Nn.new("GeometryNodeInstanceOnPoints")
        Ll.new(dele.outputs[0], inst.inputs["Points"])
        Ll.new(risco.outputs["Mesh"], inst.inputs["Instance"])
        real = Nn.new("GeometryNodeRealizeInstances")
        Ll.new(inst.outputs[0], real.inputs[0])
        smat = Nn.new("GeometryNodeSetMaterial")
        smat.inputs["Material"].default_value = m_chuva
        Ll.new(real.outputs[0], smat.inputs["Geometry"])
        Ll.new(smat.outputs[0], go_.inputs[0])
        return g

    GRUPO_CHUVA = grupo_chuva() if CHUVA else None

    def entrada(mod_, nome, valor, frame=None):
        """Define (e opcionalmente anima) uma entrada de modificador pelo nome (4.x e 5.x)."""
        ident = next(it.identifier for it in mod_.node_group.interface.items_tree
                     if getattr(it, "name", "") == nome and getattr(it, "in_out", "") == 'INPUT')
        novo = getattr(getattr(mod_, "properties", None), "inputs", None)
        if novo is not None and hasattr(novo, ident):
            item = getattr(novo, ident)
            item.value = valor
            if frame is not None:
                item.keyframe_insert("value", frame=frame)
        else:
            mod_[ident] = valor
            if frame is not None:
                mod_.keyframe_insert(data_path=f'["{ident}"]', frame=frame)

    meia = VOLTA_N / 2
    INFO_CHUVA = []                              # (x, altura, [(quadro, y, chuva)]) de cada nuvem
    RELAMPAGOS = []                              # quadros dos raios (o céu pisca depois, no ciclo de luz)
    N_NUVENS = 18
    for i in range(N_NUVENS):
        x_n = rng_n.uniform(-1.9, 1.9)            # dentro do bloco (com margem)
        y0 = rng_n.uniform(-meia, meia)
        limiar = (i + 0.5) / N_NUVENS             # esta nuvem só existe se o bioma pedir mais que isso
        z_n = rng_n.uniform(2.6, 3.1)
        esc_n = rng_n.uniform(0.7, 0.95)
        nv = bpy.data.objects.new(f"Nuvem{i + 1}", malha_nuvem(f"Nuvem{i + 1}"))
        bpy.context.scene.collection.objects.link(nv)
        nv.rotation_euler = (0, 0, rng_n.uniform(0, math.pi))
        nv.visible_shadow = False                 # a sombra cairia fora do bloco (sol inclinado)
        lado_camera = x_n > -0.6                  # deste lado ela passaria na frente da nave
        chuvas = []                               # (quadro, y, intensidade) para a chuva desta nuvem
        for f in range(1, FRAMES + 2):
            y = (y0 - vel_n * (f - 1) + meia) % VOLTA_N - meia
            nasce = suave(meia - 0.2, meia - 1.2, y)                 # cresce na borda de trás
            if lado_camera:
                some = suave(-0.8, 1.6, y)                           # desfaz antes de tapar a nave
            else:
                some = suave(-meia + 0.2, -meia + 1.2, y)            # some na borda da frente
            u = y + VELOC * (f - 1)                                  # posição no caminho (bioma embaixo)
            forma = suave(limiar - 0.08, limiar + 0.08, densidade(u))   # se forma / se desfaz
            s = esc_n * nasce * some * forma
            nv.location = (x_n, y, z_n)
            nv.scale = (s, s, s * 0.9)
            nv.keyframe_insert("location", frame=f)
            nv.keyframe_insert("scale", frame=f)
            chuvas.append((f, y, chuva_bioma(u) * s / esc_n))
        INFO_CHUVA.append((x_n, z_n, chuvas))
        # chuva caindo desta nuvem (só se em algum momento ela chover)
        if CHUVA and max(c[2] for c in chuvas) > 0.05:
            ch_o = bpy.data.objects.new(f"Chuva{i + 1}", bpy.data.meshes.new(f"Chuva{i + 1}"))
            col_sem_contorno.objects.link(ch_o)              # sem contorno preto em cada gota
            ch_o.visible_shadow = False
            md = ch_o.modifiers.new("Chuva", 'NODES')
            md.node_group = GRUPO_CHUVA
            topo = z_n - 0.12
            k_voltas = max(1, round(0.42 * FRAMES / (topo + 0.05)))   # gotas fecham o loop
            entrada(md, "Topo", topo)
            entrada(md, "Velocidade", k_voltas * (topo + 0.05) / FRAMES)
            entrada(md, "Largura X", 0.5 * esc_n)
            entrada(md, "Largura Y", 0.32 * esc_n)
            entrada(md, "Semente", i * 7)
            for (f, y, inten) in chuvas:
                ch_o.location = (x_n, y, 0.0)
                ch_o.keyframe_insert("location", frame=f)
                entrada(md, "Intensidade", min(1.0, inten), frame=f)

    # ---- TROVÕES: quando a chuva está forte, um raio sai da nuvem e bate no chão
    # (risco brilhante que pisca + clarão azulado + som de trovão)
    if CHUVA and TROVOES:
        m_raio, _, _ = novo_mat("Raio", "#eef3ff", emit=40.0)
        NAO_ESTILIZAR_EXTRA.add("Raio")
        rng_r = random.Random(7)
        forca_q = {f: sum(min(1.0, c[2]) for (_, _, chs) in INFO_CHUVA for c in chs if c[0] == f)
                   for f in range(1, FRAMES + 1)}
        pico = max(forca_q.values()) or 1.0
        proibido = set()                                 # longe das explosões dos combates
        for (_, _, f_hit) in COMBATES:
            for fc in (f_hit, f_hit + QUEDA):
                proibido.update(range(fc - 14, fc + 15))
        escolhidos = []
        for f in sorted(forca_q, key=lambda q: -forca_q[q]):
            if forca_q[f] < 0.55 * pico or len(escolhidos) >= N_RAIOS:
                continue
            if f in proibido or f < 3 or f > FRAMES - 6:
                continue
            if all(abs(f - e) >= 32 for e in escolhidos):
                escolhidos.append(f)
        RELAMPAGOS.extend(sorted(escolhidos))
        for f in sorted(escolhidos):
            # nuvem que chove forte nesse quadro, de preferência do lado da câmera (raio não some atrás do morro)
            def nota(it):
                c = next(c for c in it[2] if c[0] == f)
                return min(1.0, c[2]) + 0.25 * (it[0] - c[1]) / 3.0
            x_n, z_n, chs = max(INFO_CHUVA, key=nota)
            y_n = next(c[1] for c in chs if c[0] == f)
            topo = Vector((x_n + rng_r.uniform(-0.15, 0.15), y_n, z_n - 0.15))
            # risco em zigue-zague (pontos relativos ao topo) + um galho
            cv = bpy.data.curves.new(f"Raio_{f}", 'CURVE')
            cv.dimensions = '3D'
            cv.bevel_depth = 0.017
            cv.bevel_resolution = 1
            desce = topo.z - 0.05
            alvo_x, alvo_y = rng_r.uniform(-0.25, 0.25), rng_r.uniform(-0.2, 0.2)
            pts, n_seg = [], 10
            for k in range(n_seg + 1):
                t = k / n_seg
                j = 0.0 if k in (0, n_seg) else 0.11
                pts.append((alvo_x * t + rng_r.uniform(-j, j), alvo_y * t + rng_r.uniform(-j, j), -desce * t))
            galho_ini = pts[4]
            galho = [galho_ini]
            for k in range(1, 4):
                galho.append((galho[-1][0] + rng_r.uniform(0.06, 0.14), galho[-1][1] + rng_r.uniform(-0.05, 0.05),
                              galho[-1][2] - rng_r.uniform(0.12, 0.2)))
            for lista in (pts, galho):
                sp = cv.splines.new('POLY')
                sp.points.add(len(lista) - 1)
                for p_, (a_, b_, c_) in zip(sp.points, lista):
                    p_.co = (a_, b_, c_, 1.0)
            cv.materials.append(m_raio)
            raio = bpy.data.objects.new(f"Raio_{f}", cv)
            col_sem_contorno.objects.link(raio)
            raio.location = topo
            raio.visible_shadow = False
            # pisca: acende, apaga, acende de novo e some
            for ff, e in ((f - 1, 0), (f, 1), (f + 1, 0), (f + 2, 1), (f + 3, 1), (f + 4, 0)):
                raio.scale = (e, e, e)
                raio.keyframe_insert("scale", frame=ff)
            bpy.ops.object.light_add(type='POINT', location=topo + Vector((alvo_x / 2, alvo_y / 2, -desce / 2)))
            luz = bpy.context.active_object
            luz.name = f"Relampago_{f}"
            luz.data.color = hexrgb("#cfdcff")
            luz.data.shadow_soft_size = 1.2
            for ff, e in ((f - 1, 0), (f, 5000), (f + 1, 700), (f + 2, 3500), (f + 3, 1500), (f + 6, 0)):
                luz.data.energy = e
                luz.data.keyframe_insert("energy", frame=ff)
            SONS.append(('trovao', f, topo.x))

    # =================================================================
    # ACONTECIMENTOS DE CADA BIOMA
    #   deserto: tempestade de areia | neve: avalanche | vulcão: erupção
    # =================================================================
    if EVENTOS_BIOMA and BIOMAS:
        rng_ev = random.Random(99)
        proib_ev = set()                                   # longe das explosões dos combates
        for (_, _, f_hit) in COMBATES:
            for fc in (f_hit, f_hit + QUEDA):
                proib_ev.update(range(fc - 16, fc + 17))

        def bioma_centro(f, nome):
            return pesos_py(VELOC * (f - 1)).get(nome, 0.0)         # bioma embaixo do centro do bloco

        def melhor_quadro(nome, minimo=0.9, evitar=()):
            """Quadros em que o bioma domina o bloco, longe dos combates e de outros eventos."""
            bons = [f for f in range(20, FRAMES - 60) if bioma_centro(f, nome) >= minimo
                    and f not in proib_ev and all(abs(f - e) > 40 for e in evitar)]
            return bons

        from mathutils.bvhtree import BVHTree
        CHAO = {}                                          # quadro -> (vértices, BVH) do terreno

        def pontos_terreno(f):
            """Vértices do terreno (já com o relevo) no quadro f."""
            if f not in CHAO:
                cena_e = bpy.context.scene
                cena_e.frame_set(f)
                dg = bpy.context.evaluated_depsgraph_get()
                ev = terreno.evaluated_get(dg)
                me_e = ev.to_mesh()
                vs = [ev.matrix_world @ v.co for v in me_e.vertices]
                bvh_e = BVHTree.FromPolygons(vs, [tuple(p.vertices) for p in me_e.polygons], all_triangles=False)
                ev.to_mesh_clear()
                CHAO[f] = (vs, bvh_e)
            return CHAO[f][0]

        def altura_chao(x, y, f, f_ref=None):
            """Altura do chão em (x, y) no quadro f, usando o terreno do quadro f_ref
            (o relevo só rola: no quadro f ele está deslocado VELOC*(f - f_ref) para trás)."""
            if f_ref is None:
                f_ref = min(FRAMES, max(1, 8 * round(f / 8)))
            pontos_terreno(f_ref)
            hit = CHAO[f_ref][1].ray_cast(Vector((x, y + VELOC * (f - f_ref), 5.0)), Vector((0, 0, -1)))
            return hit[0].z if hit[0] is not None else 0.0

        def pico(f, z_min, longe_da_nave=1.0, y_min=-0.6):
            """Pico alto dentro do bloco, longe do caminho da nave, que ainda vai ficar visível."""
            vs = pontos_terreno(f)
            nx = nave_x(f)
            cand = [v for v in vs if v.z > z_min and abs(v.x) < TAM / 2 - 0.7 and y_min < v.y < TAM / 2 - 0.6
                    and abs(v.x - nx) > longe_da_nave]
            if not cand:
                return None, vs
            return max(cand, key=lambda v: v.z + 0.15 * (v.x - v.y)), vs   # alto e do lado da câmera

        def com_chao_q(p, f0, f1):
            return Vector((p.x, p.y - VELOC * (f1 - f0), p.z))

        def vida_no_bloco(p, vida):
            """Encurta a vida de uma partícula para ela sumir antes de sair pela frente do bloco."""
            return min(vida, int((p.y - (-TAM / 2 + 0.25)) / VELOC))

        # ------------------------------------------------ deserto: tempestade de areia
        TEMPESTADE = {f: suave(0.55, 0.95, bioma_centro(f, "deserto")) for f in range(1, FRAMES + 1)}
        def volume_atmosfera(nome, cor, escala, centro, bioma, dens):
            m = bpy.data.materials.new(nome); m.use_nodes = True
            NAO_ESTILIZAR_EXTRA.add(nome)
            nt = m.node_tree; nt.nodes.clear(); n = nt.nodes; l = nt.links
            out = n.new('ShaderNodeOutputMaterial'); vol = n.new('ShaderNodeVolumePrincipled')
            vol.inputs['Color'].default_value = (*hexrgb(cor), 1); vol.inputs['Anisotropy'].default_value = 0.2
            l.new(vol.outputs['Volume'], out.inputs['Volume'])
            tex = n.new('ShaderNodeTexCoord'); noise = n.new('ShaderNodeTexNoise'); noise.noise_dimensions = '4D'
            noise.inputs['Scale'].default_value = 4; noise.inputs['Detail'].default_value = 3
            l.new(tex.outputs['Generated'], noise.inputs['Vector'])
            dist = n.new('ShaderNodeVectorMath'); dist.operation = 'DISTANCE'; dist.inputs[1].default_value = (0.5,0.5,0.5)
            l.new(tex.outputs['Generated'], dist.inputs[0]); edge = n.new('ShaderNodeMapRange'); edge.inputs['From Min'].default_value = 0.12; edge.inputs['From Max'].default_value = 0.49; edge.inputs['To Min'].default_value = 1; edge.inputs['To Max'].default_value = 0
            l.new(dist.outputs['Value'], edge.inputs['Value'])
            mul = n.new('ShaderNodeMath'); mul.operation = 'MULTIPLY'; l.new(noise.outputs['Fac'], mul.inputs[0]); l.new(edge.outputs[0], mul.inputs[1])
            gain = n.new('ShaderNodeMath'); gain.operation = 'MULTIPLY'; l.new(mul.outputs[0], gain.inputs[0]); l.new(gain.outputs[0], vol.inputs['Density'])
            bpy.ops.mesh.primitive_cube_add(size=2, location=centro); ob = bpy.context.object; ob.name = nome; ob.scale = escala; ob.data.materials.append(m)
            for c in list(ob.users_collection): c.objects.unlink(ob)
            COL_CONTORNO.objects.link(ob)
            for f in list(range(1, FRAMES+1, 4))+[FRAMES+1]:
                t = OMEGA*(f-1); w = suave(0.35,0.9,bioma_centro(f,bioma))
                gain.inputs[1].default_value = dens*w; gain.inputs[1].keyframe_insert('default_value',frame=f)
                noise.inputs['W'].default_value = 1.5+math.sin(t); noise.inputs['W'].keyframe_insert('default_value',frame=f)
                ob.location.x = centro[0]+0.35*math.sin(t); ob.keyframe_insert('location',frame=f)
            return ob
        if 'deserto' in ORDEM_BIOMAS:
            volume_atmosfera('Poeira volumetrica V5','#b78355',(2.8,2.7,0.85),(0,0,0.55),'deserto',2.4)
        if 'floresta' in ORDEM_BIOMAS:
            for x,y in [(-1.1,0.5),(1.1,-0.7),(0,1.5)]:
                volume_atmosfera('Neblina floresta '+str(x)+' '+str(y),'#d2e4ed',(1.25,1.15,0.42),(x,y,0.35),'floresta',0.65)
        if CACHOEIRA_V7:
            # V7.3: cachoeira nova. Riacho no topo do pico, lâmina em arco saindo da beirada,
            # listras brancas descendo (loop perfeito: nº inteiro de ciclos na VOLTA),
            # camada de fundo mais escura e espuma fervendo no poço. Tudo é feito em y=0,
            # preso a um "pai" que anda junto com a montanha (v7_y_local).
            rng_c = random.Random(CONFIG['seed'] + 77)
            def mat_cascata():
                m = bpy.data.materials.new('Agua cascata V7'); m.use_nodes = True
                nt = m.node_tree; n = nt.nodes; l = nt.links
                b = next(x for x in n if x.type == 'BSDF_PRINCIPLED')
                b.inputs['Roughness'].default_value = 0.15
                fl = n.new('ShaderNodeAttribute'); fl.attribute_type = 'GEOMETRY'; fl.attribute_name = 'fluxo'
                sp = n.new('ShaderNodeSeparateXYZ'); l.new(fl.outputs['Vector'], sp.inputs[0])
                tr = n.new('ShaderNodeAttribute'); tr.attribute_type = 'VIEW_LAYER'; tr.attribute_name = 'tempo_rola'
                k = max(1, round(0.4 * FRAMES))
                cu = n.new('ShaderNodeCombineXYZ'); l.new(nmath(nt, 'MULTIPLY', sp.outputs['X'], 7.0), cu.inputs['X'])
                nz = n.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 1.0; nz.inputs['Detail'].default_value = 2.0
                l.new(cu.outputs[0], nz.inputs['Vector'])
                fase = nmath(nt, 'SUBTRACT', nmath(nt, 'MULTIPLY', sp.outputs['Y'], 10.0),
                             nmath(nt, 'MULTIPLY', tr.outputs['Fac'], k / VOLTA))
                fase = nmath(nt, 'ADD', fase, nmath(nt, 'MULTIPLY', nz.outputs['Fac'], 2.5))
                onda = nmath(nt, 'SINE', nmath(nt, 'MULTIPLY', fase, 2 * math.pi))
                faixa = map_range(nt, onda, 0.45, 0.95, 0.0, 1.0)
                faixa = nmath(nt, 'MAXIMUM', faixa, map_range(nt, sp.outputs['Y'], 0.72, 1.0, 0.0, 0.9))
                azul = n.new('ShaderNodeRGB'); azul.outputs[0].default_value = rgba('#6cc9e6')
                branco = n.new('ShaderNodeRGB'); branco.outputs[0].default_value = rgba('#f4fdff')
                cor = mix_cor(nt, faixa, azul.outputs[0], branco.outputs[0])
                l.new(cor, b.inputs['Base Color']); l.new(cor, b.inputs['Emission Color'])
                b.inputs['Emission Strength'].default_value = 0.35
                m.diffuse_color = rgba('#8cd9ee')
                return m
            mat = mat_cascata()
            fundo,_,_ = novo_mat('Agua funda V7','#3f9fc4',rough=0.2,emit=0.15)
            espuma,_,_ = novo_mat('Espuma cascata V7','#f2fbff',rough=0.6,emit=0.35)
            NAO_ESTILIZAR_EXTRA.update({'Agua cascata V7','Agua funda V7','Espuma cascata V7'})
            pai = bpy.data.objects.new('Cachoeira V7', None); COL_CONTORNO.objects.link(pai)
            obs = []
            def malha(nome, verts, faces, material, fluxo=None):
                me = bpy.data.meshes.new(nome); me.from_pydata(verts, [], faces); me.update()
                if fluxo:
                    at = me.attributes.new('fluxo', 'FLOAT_VECTOR', 'POINT')
                    for i, v in enumerate(fluxo): at.data[i].vector = v
                try: me.shade_smooth()
                except Exception: pass
                ob = bpy.data.objects.new(nome, me); COL_CONTORNO.objects.link(ob); me.materials.append(material)
                ob.parent = pai; ob.visible_shadow = False; obs.append(ob)
                return ob
            def perfil_z(x):
                for (xa,za),(xb,zb) in zip(V7_PROFILE, V7_PROFILE[1:]):
                    if xa <= x <= xb: return za + (zb-za)*(x-xa)/(xb-xa)
                return V7_PROFILE[-1][1]
            # caminho: riacho no topo -> arco de queda livre até o poço
            x0, z0 = V7_LIP_X + 0.01, V7_LIP_Z + 0.05
            path = []                                       # (x, z, meia largura)
            for j in range(6):
                x = -2.56 + (x0 + 2.56) * j / 6
                path.append((x, perfil_z(x) + 0.07, 0.045))
            ALCANCE = 0.30
            for j in range(17):
                s = j / 16
                path.append((x0 + ALCANCE * s, z0 - (z0 - NIVEL) * s * s, 0.06 + 0.06 * s))
            comp = [0.0]
            for (xa,za,_),(xb,zb,_) in zip(path, path[1:]):
                comp.append(comp[-1] + math.hypot(xb-xa, zb-za))
            def lamina(nome, material, dx=0.0, larg=1.0, ini=0):
                vv, ff, fx = [], [], []
                for j, (x, z, w) in enumerate(path[ini:]):
                    v = comp[ini + j] / comp[-1]
                    for side in (-1, 1):
                        vv.append((x + dx, side * w * larg, z)); fx.append(((side + 1) / 2 * w / 0.12, v, 0.0))
                    if j: ff.append((2*j-2, 2*j, 2*j+1, 2*j-1))
                return malha(nome, vv, ff, material, fx)
            lamina('Cachoeira V7 agua', mat)
            lamina('Cachoeira V7 fundo', fundo, dx=-0.02, larg=1.25, ini=5)
            # espuma fervendo + névoa no pé da queda
            xe = path[-1][0]
            bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1.0)
            bola = bpy.context.active_object; me_bola = bola.data; bpy.data.objects.remove(bola)
            try: me_bola.shade_smooth()
            except Exception: pass
            me_bola.materials.append(espuma)
            puffs = [(xe + rng_c.uniform(-0.05, 0.08), rng_c.uniform(-0.15, 0.15), NIVEL + 0.01, rng_c.uniform(0.045, 0.075))
                     for _ in range(9)]
            puffs += [(xe - 0.04, -0.07, NIVEL + 0.07, 0.1), (xe - 0.02, 0.08, NIVEL + 0.08, 0.09)]
            for i, (px, py, pz, r) in enumerate(puffs):
                ob = bpy.data.objects.new('Espuma V7', me_bola); COL_CONTORNO.objects.link(ob)
                ob.parent = pai; ob.location = (px, py, pz); ob.visible_shadow = False; obs.append(ob)
                keys = list(range(1, FRAMES + 2, 3))
                if keys[-1] != FRAMES + 1: keys.append(FRAMES + 1)
                primeiro = None
                for f in keys:
                    k = r * rng_c.uniform(0.6, 1.25)
                    if primeiro is None: primeiro = k
                    if f == FRAMES + 1: k = primeiro             # fecha o loop
                    ob.scale = (k, k, k * 0.8); ob.keyframe_insert('scale', frame=f)
            for f in range(1,FRAMES+2):
                y=v7_y_local(f)
                # perto da parede a água afina até sumir junto com a montanha (sem sair do bloco)
                aperto=max(0.0,min(1.0,(TAM/2-abs(y))/0.2))
                visible=aperto>0.02
                pai.location.y=y; pai.keyframe_insert('location',index=1,frame=f)
                pai.scale.y=max(aperto,0.02); pai.keyframe_insert('scale',index=1,frame=f)
                for ob in obs:
                    ob.hide_render=not visible; ob.hide_viewport=not visible
                    for prop in ('hide_render','hide_viewport'): ob.keyframe_insert(prop,frame=f)
        trechos, dentro = [], None                          # trechos com vento (para o som)
        for f in range(1, FRAMES + 2):
            ativo = f <= FRAMES and TEMPESTADE[f] > 0.05
            if ativo and dentro is None:
                dentro = f
            if not ativo and dentro is not None:
                trechos.append((dentro, f))
                dentro = None
        # emenda o trecho do fim com o do começo (o som é circular)
        if len(trechos) >= 2 and trechos[0][0] == 1 and trechos[-1][1] == FRAMES + 1:
            ini_t, _ = trechos.pop()
            trechos[0] = (ini_t, trechos[0][1] + FRAMES)
        for (a_, b_) in trechos:
            SONS.append(('vento', a_, b_, [TEMPESTADE[((q - 1) % FRAMES) + 1] for q in range(a_, b_)]))

        # ------------------------------------------------ vulcão: erupção
        m_lava, _, _ = novo_mat("LavaBomba", "#ff7a1a", emit=14.0)
        m_cinza, _, _ = novo_mat("Cinza", "#8d7f86", rough=1.0)
        m_cinza2, _, _ = novo_mat("Cinza2", "#5e5158", rough=1.0)
        NAO_ESTILIZAR_EXTRA.add("LavaBomba")
        ERUPCOES = []
        for _ in range(N_ERUPCOES):
            bons = melhor_quadro("vulcao", 0.85, ERUPCOES)
            if not bons:
                break
            ERUPCOES.append(bons[len(bons) // 3] if not ERUPCOES else bons[-1])
        for f0 in ERUPCOES:
            cr, _ = pico(f0, 0.9)
            if cr is None:
                continue
            cr = cr + Vector((0, 0, 0.03))
            cratera = lambda q: com_chao_q(cr, f0, q)
            # bombas de lava: sobem e caem em arco (o chão vai levando)
            for k in range(40):
                fb = f0 + rng_ev.randint(0, 18)
                p = cratera(fb)
                v = Vector((rng_ev.uniform(-0.035, 0.035), rng_ev.uniform(-0.025, 0.035), rng_ev.uniform(0.07, 0.14)))
                o = bpy.data.objects.new("BombaLava", malha_compartilhada(MALHA_BOLA, m_lava))
                bpy.context.scene.collection.objects.link(o)
                r_b = rng_ev.uniform(0.03, 0.055)
                o.scale = (0, 0, 0)
                o.keyframe_insert("scale", frame=fb - 1)
                f = fb
                while f <= FRAMES:
                    v.z -= 0.0085
                    p = p + v - Vector((0, VELOC, 0))
                    o.location = p
                    o.scale = (r_b, r_b, r_b)
                    o.keyframe_insert("location", frame=f)
                    o.keyframe_insert("scale", frame=f)
                    vt = vida_no_bloco(p, 7)
                    if f % 2 == 0 and vt > 3:                       # rastrinho de fumaça
                        particula(m_cinza2, f, f + vt, p.copy(), com_chao(p, f, f + vt, 0.04), 0.015, 0.0,
                                  rpico=0.035)
                    fora = abs(p.x) > TAM / 2 - 0.1 or abs(p.y) > TAM / 2 - 0.1
                    if fora or (v.z < 0 and p.z <= altura_chao(p.x, p.y, f) + 0.02):
                        if not fora:                                # respingo de lava no chão
                            particula(m_fogo2, f, f + 5, p.copy(), p.copy(), 0.03, 0.0, rpico=0.08)
                        break
                    f += 1
                o.scale = (0, 0, 0)
                o.keyframe_insert("scale", frame=min(f + 1, FRAMES + 1))
            # coluna de cinza saindo da cratera, subindo e engrossando
            for k in range(0, 46, 2):
                f = f0 + k
                if f + 30 > FRAMES:
                    break
                p0 = cratera(f)
                vida = vida_no_bloco(p0, rng_ev.randint(24, 34))
                if vida < 8:
                    break
                topo_c = p0 + Vector((rng_ev.uniform(-0.1, 0.25), 0, rng_ev.uniform(0.8, 1.2) * (1 - k / 70)))
                particula(rng_ev.choice([m_cinza, m_cinza2, m_cinza]), f, f + vida, p0,
                          com_chao(topo_c, f, f + vida), 0.08, 0.12, rpico=rng_ev.uniform(0.2, 0.34),
                          malha=MALHA_BOLA_LISA)
                if k < 22:                                          # chafariz de lava na boca
                    particula(rng_ev.choice([m_fogo, m_fogo2, m_lava]), f, f + 6, p0,
                              p0 + Vector((rng_ev.uniform(-0.05, 0.05), 0, rng_ev.uniform(0.2, 0.4))),
                              0.06, 0.02, rpico=rng_ev.uniform(0.12, 0.18))
            # brilho laranja na cratera (pulsando)
            bpy.ops.object.light_add(type='POINT', location=cr)
            lz = bpy.context.active_object
            lz.name = "Erupcao"
            lz.data.color = hexrgb("#ff7a2a")
            lz.data.shadow_soft_size = 0.4
            for k, e in ((-1, 0), (0, 1500), (3, 700), (6, 1100), (12, 600), (20, 800), (32, 300), (46, 0)):
                lz.data.energy = e
                lz.data.keyframe_insert("energy", frame=f0 + k)
                lz.location = cratera(f0 + k) + Vector((0, 0, 0.15))
                lz.keyframe_insert("location", frame=f0 + k)
            onda_choque(cr, f0, 1.1)
            IMPACTOS.append((f0, 0.7))                               # chão treme um pouco
            SONS.append(('erupcao', f0, cr.x))

        # ------------------------------------------------ neve: avalanche
        m_avalanche, _, _ = novo_mat("Avalanche", "#ffffff", rough=1.0)
        m_avalanche2, _, _ = novo_mat("Avalanche2", "#9fb2cc", rough=1.0)    # sombra azulada (contraste)
        AVALANCHES = []
        bons = melhor_quadro("neve", 0.75)
        if bons:
            AVALANCHES.append(bons[0])                     # mais cedo = ainda com luz do pôr do sol
        for f0 in AVALANCHES:
            topo_a, vs = pico(f0, 1.1, y_min=-0.2)
            if topo_a is None:
                continue
            # pé do morro: ponto mais baixo num raio, de preferência do lado da câmera
            perto = [v for v in vs if (Vector((v.x, v.y)) - Vector((topo_a.x, topo_a.y))).length < 1.1
                     and v.z > -0.05 and abs(v.x) < TAM / 2 - 0.2 and abs(v.y) < TAM / 2 - 0.2]
            pe = min(perto, key=lambda v: v.z - 0.25 * (v.x - v.y))
            DUR_A = 34
            for k in range(DUR_A):
                f = f0 + k
                s = (k / DUR_A) ** 1.4                                # acelera morro abaixo
                # frente da avalanche descendo pela SUPERFÍCIE do morro (não por dentro dele)
                fx, fy = topo_a.x + (pe.x - topo_a.x) * s, topo_a.y + (pe.y - topo_a.y) * s
                fy -= VELOC * (f - f0)                                # o morro vai rolando
                frente = Vector((fx, fy, altura_chao(fx, fy, f, f0) + 0.05))
                larg = 0.08 + 0.3 * s                                 # vai abrindo em leque
                for _ in range(5):
                    vida = rng_ev.randint(22, 36)
                    ox, oy = rng_ev.uniform(-larg, larg), rng_ev.uniform(-larg, larg)
                    p0 = Vector((frente.x + ox, frente.y + oy,
                                 altura_chao(frente.x + ox, frente.y + oy, f, f0) + 0.04))
                    p1 = com_chao(p0 + Vector((0, 0, rng_ev.uniform(0.1, 0.25))), f, f + vida)
                    particula(rng_ev.choice([m_avalanche, m_avalanche, m_avalanche2]), f, f + vida, p0, p1,
                              0.06, 0.05, rpico=rng_ev.uniform(0.17, 0.28) * (0.7 + 0.9 * s),
                              malha=MALHA_BOLA_LISA)
            SONS.append(('avalanche', f0, f0 + DUR_A + 25, topo_a.x))
        # ------------------------------------------------ pedrinhas despencando da borda da frente
        # o chão rola para a frente; de vez em quando umas pedrinhas chegam na beirada,
        # rolam para fora e caem pela lateral até o chão lá embaixo, quicando.
        N_PEDRINHAS = 0
        if PEDRINHAS:
            m_pedrinha, _, _ = novo_mat("Pedrinha", "#5e4b47", rough=0.9)
            m_pedrinha2, _, _ = novo_mat("Pedrinha2", "#8a7468", rough=0.9)
            for _ in range(16):                                  # grupinhos de pedras por loop
                f_g = rng_ev.randint(5, FRAMES - 45)
                x_g = rng_ev.uniform(-TAM / 2 + 0.3, TAM / 2 - 0.3)
                for j in range(rng_ev.randint(1, 4)):
                    f = f_g + rng_ev.randint(0, 6)
                    r = rng_ev.uniform(0.03, 0.06)
                    x = x_g + rng_ev.uniform(-0.12, 0.12)
                    y = -TAM / 2 + 4 * VELOC
                    z = max(NIVEL if CACHOEIRAS else -0.07, altura_chao(x, y, f)) + r * 0.7
                    o = bpy.data.objects.new("Pedrinha", MALHA_BOLA.copy())
                    o.data.materials.clear()
                    o.data.materials.append(rng_ev.choice([m_pedrinha, m_pedrinha, m_pedrinha2]))
                    bpy.context.scene.collection.objects.link(o)
                    dims = (r * rng_ev.uniform(0.9, 1.4), r * rng_ev.uniform(0.7, 1.1), r * rng_ev.uniform(0.6, 0.9))
                    o.scale = (0, 0, 0)
                    o.keyframe_insert("scale", frame=f - 1)
                    p = Vector((x, y, z))
                    v = Vector((rng_ev.uniform(-0.004, 0.004), -VELOC, 0.0))
                    giro = Vector((rng_ev.uniform(-0.6, -0.3), rng_ev.uniform(-0.2, 0.2), 0))
                    rot = Vector((0, 0, rng_ev.uniform(0, 6.28)))
                    quiques, parado = 0, 0
                    while f <= FRAMES:
                        if p.y > -TAM / 2:                        # ainda em cima: vai com o chão
                            p.y -= VELOC
                            rot.x -= VELOC / r * 0.5               # rolando
                        else:
                            if parado == 0:
                                v.y = max(v.y, -0.018) if quiques == 0 else v.y   # cai rente à parede
                                v.z -= 0.006                       # gravidade
                                p += v
                                rot += giro
                                if p.z <= FUNDO + dims[2]:
                                    p.z = FUNDO + dims[2]
                                    if quiques < 1 and v.z < -0.03:
                                        v.z, v.y = -v.z * 0.3, v.y * 0.6
                                        quiques += 1
                                    else:
                                        parado = 1
                            else:
                                parado += 1
                        o.location = p
                        o.rotation_euler = rot
                        e = 1.0 if parado < 10 else max(0.0, 1 - (parado - 10) / 6)
                        o.scale = tuple(d * e for d in dims)
                        for at in ("location", "rotation_euler", "scale"):
                            o.keyframe_insert(at, frame=f)
                        if e <= 0:
                            break
                        f += 1
                    o.scale = (0, 0, 0)
                    o.keyframe_insert("scale", frame=min(f + 1, FRAMES + 1))
                    N_PEDRINHAS += 1
        bpy.context.scene.frame_set(1)
        print("[EVENTOS] pedrinhas:", N_PEDRINHAS)
        print("[EVENTOS] erupcoes:", ERUPCOES, "avalanches:", AVALANCHES,
              "vento:", [(a_, b_) for (_, a_, b_, _) in [s for s in SONS if s[0] == 'vento']])

prefs.keyframe_new_interpolation_type = interp_antiga

# ---------------------------------------------------------------------
# luz, céu, câmera e render
# ---------------------------------------------------------------------
bpy.ops.object.light_add(type='SUN', location=(5, -5, 8))
sol = bpy.context.active_object
sol.name = "Sol"
sol.data.energy = 4.0
sol.data.angle = math.radians(1.5)
sol.data.color = hexrgb("#fff4e6")
sol.rotation_euler = (math.radians(58), 0, math.radians(-50))

world = bpy.context.scene.world or bpy.data.worlds.new("World")
bpy.context.scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs["Color"].default_value = rgba("#b8a6e0")
bg.inputs["Strength"].default_value = 0.35

# ---------------------------------------------------------------------
# CICLO DE DIA E NOITE (em loop): dia -> pôr do sol -> noite -> amanhecer -> dia
# Anima o sol (vira "lua" à noite), o fundo e a "tinta_luz" que tinge os
# materiais estilizados. Fogo, balas, chamas e luzes continuam brilhando.
# ---------------------------------------------------------------------
cena_ciclo = bpy.context.scene
cena_ciclo["tinta_luz"] = [1.0, 1.0, 1.0]
if DIA_NOITE:
    DIA = dict(tinta=(1.0, 1.0, 1.0), sol="#fff4e6", e=4.0, rot=(58, -50), fundo="#b8a6e0", forca=0.35)
    POR = dict(tinta=(1.0, 0.74, 0.6), sol="#ffa060", e=3.2, rot=(74, -78), fundo="#f0a080", forca=0.30)
    NOITE = dict(tinta=(0.26, 0.31, 0.6), sol="#9fb4ff", e=2.2, rot=(48, -125), fundo="#2a2f6a", forca=0.15)
    AURORA = dict(tinta=(0.92, 0.74, 0.86), sol="#ffc9a8", e=2.8, rot=(72, -20), fundo="#c8a0c8", forca=0.25)
    # (fração do vídeo, etapa) -- o último ponto é igual ao primeiro: fecha o loop
    ETAPAS = [(0.0, DIA), (0.26, DIA), (0.39, POR), (0.51, NOITE), (0.82, NOITE), (0.93, AURORA), (1.0, DIA)]
    for frac, et in ETAPAS:
        f = 1 + round(frac * FRAMES)
        cena_ciclo["tinta_luz"] = list(et["tinta"])
        cena_ciclo.keyframe_insert('["tinta_luz"]', frame=f)
        sol.data.color = hexrgb(et["sol"])
        sol.data.energy = et["e"]
        sol.data.keyframe_insert("color", frame=f)
        sol.data.keyframe_insert("energy", frame=f)
        sol.rotation_euler = (math.radians(et["rot"][0]), 0, math.radians(et["rot"][1]))
        sol.keyframe_insert("rotation_euler", frame=f)
        bg.inputs["Color"].default_value = rgba(et["fundo"])
        bg.inputs["Strength"].default_value = et["forca"]
        bg.inputs["Color"].keyframe_insert("default_value", frame=f)
        bg.inputs["Strength"].keyframe_insert("default_value", frame=f)

# relâmpago: o sol e o céu piscam forte no quadro do raio (por cima do ciclo de dia e noite)
PISCA = ((-1, 1.0), (0, 2.6), (1, 1.3), (2, 2.2), (3, 1.6), (6, 1.0))
for f in (RELAMPAGOS if NUVENS else []):
    for (dono, prop) in ((sol.data, "energy"), (bg.inputs["Strength"], "default_value")):
        base = {}
        for d, _ in PISCA:                               # valor que o ciclo de luz já tinha
            bpy.context.scene.frame_set(f + d)
            base[d] = getattr(dono, prop)
        for d, mult in PISCA:
            setattr(dono, prop, base[d] * mult)
            dono.keyframe_insert(prop, frame=f + d)
bpy.context.scene.frame_set(1)

# tempestade de areia: o sol fica fraco e o céu amarelado enquanto ela passa
_tempestade = globals().get("TEMPESTADE")
if _tempestade:
    cor_areia = hexrgb("#d9a46e")
    marcas = sorted(set([f for f in range(1, FRAMES + 1, 6)] + [FRAMES]))
    base_s, base_c, base_f = {}, {}, {}
    for f in marcas:
        bpy.context.scene.frame_set(f)
        base_s[f] = sol.data.energy
        base_c[f] = tuple(bg.inputs["Color"].default_value)
        base_f[f] = bg.inputs["Strength"].default_value
    for f in marcas:
        i_t = _tempestade[f]
        if i_t <= 0.0 and all(_tempestade[q] <= 0.0 for q in range(max(1, f - 6), min(FRAMES, f + 6) + 1)):
            continue
        sol.data.energy = base_s[f] * (1 - 0.4 * i_t)
        sol.data.keyframe_insert("energy", frame=f)
        bg.inputs["Color"].default_value = tuple(base_c[f][k] * (1 - 0.6 * i_t) + cor_areia[k] * 0.6 * i_t
                                                 for k in range(3)) + (1.0,)
        bg.inputs["Color"].keyframe_insert("default_value", frame=f)
    bpy.context.scene.frame_set(1)

alvo = (0.0, 0.0, -0.1)
el, az, dist = math.radians(55), math.radians(45), 30
bpy.ops.object.camera_add(location=(alvo[0] + dist * math.sin(el) * math.sin(az),
                                    alvo[1] - dist * math.sin(el) * math.cos(az),
                                    alvo[2] + dist * math.cos(el)))
cam = bpy.context.active_object
cam.name = "Camera_Iso"
cam.data.type = 'ORTHO'
cam.data.ortho_scale = 11.2
cam.data.clip_end = 200
cam.rotation_euler = (el, 0, az)
bpy.context.scene.camera = cam

# tremor de câmera em cada impacto (desloca o enquadramento e volta, decaindo)
prefs.keyframe_new_interpolation_type = 'LINEAR'
cam.data.shift_x = cam.data.shift_y = 0.0
cam.data.keyframe_insert("shift_x", frame=1)
cam.data.keyframe_insert("shift_y", frame=1)
for (f0, forca) in IMPACTOS:
    cam.data.shift_x = cam.data.shift_y = 0.0
    cam.data.keyframe_insert("shift_x", frame=f0 - 1)
    cam.data.keyframe_insert("shift_y", frame=f0 - 1)
    for k in range(12):
        amp = 0.012 * forca * (1 - k / 12) ** 1.5
        cam.data.shift_x = random.uniform(-amp, amp)
        cam.data.shift_y = random.uniform(-amp, amp)
        cam.data.keyframe_insert("shift_x", frame=f0 + k)
        cam.data.keyframe_insert("shift_y", frame=f0 + k)
    cam.data.shift_x = cam.data.shift_y = 0.0
    cam.data.keyframe_insert("shift_x", frame=f0 + 12)
    cam.data.keyframe_insert("shift_y", frame=f0 + 12)
prefs.keyframe_new_interpolation_type = interp_antiga

cena = bpy.context.scene
cena.frame_start, cena.frame_end = 1, FRAMES
cena.render.fps = 30
cena.render.resolution_x = cena.render.resolution_y = 1080
cena.render.resolution_percentage = 50 if PERFIL == "PREVIEW" else 100
for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
    try:
        cena.render.engine = engine
        break
    except TypeError:
        continue
for attr, val in (("use_raytracing", PERFIL not in ("PREVIEW", "RAPIDA")), ("taa_render_samples", {"PREVIEW": 8, "RAPIDA": 16, "FINAL": 32, "ULTRA": 64}[PERFIL]), ("use_gtao", True),
                  ("use_shadows", True)):
    try:
        setattr(cena.eevee, attr, val)
    except Exception:
        pass
try:
    cena.view_settings.view_transform = 'Standard'
    cena.view_settings.look = 'None'
except TypeError:
    pass
# saída em vídeo MP4 (Ctrl+F12)
try:
    try:
        cena.render.image_settings.media_type = 'VIDEO'   # Blender 5
    except Exception:
        pass
    cena.render.image_settings.file_format = 'FFMPEG'
    cena.render.ffmpeg.format = 'MPEG4'
    cena.render.ffmpeg.codec = 'H264'
    cena.render.ffmpeg.constant_rate_factor = 'HIGH'
    cena.render.filepath = "//diorama_procedural_"
    if SOM:
        cena.render.ffmpeg.audio_codec = 'AAC'
        cena.render.ffmpeg.audio_bitrate = 192
        cena.render.ffmpeg.audio_channels = 'STEREO'
        cena.render.ffmpeg.audio_mixrate = 48000
except Exception as e:
    WARNINGS.append("Video: " + str(e))
    print("Configuracao de video incompleta:", e)


# ---------------------------------------------------------------------
# SOM: motor do jato, míssil, explosões, queda, fogo e música.
# Tudo é sintetizado aqui (numpy) num "buffer circular" de FRAMES quadros:
# o que passa do fim continua no começo -> o áudio também emenda no loop.
# ---------------------------------------------------------------------
def gerar_som(caminho, fps=30):
    import numpy as np
    import wave
    SR = 48000
    N = int(round(SR * FRAMES / fps))
    DUR = N / SR
    rng = np.random.default_rng(11)
    t = np.arange(N) / SR

    def filtro(sig, f_lo, f_hi, ordem=2):
        X = np.fft.rfft(sig)
        fr = np.fft.rfftfreq(len(sig), 1 / SR)
        fr[0] = 1e-3
        g = np.ones_like(fr)
        if f_lo:
            g /= np.sqrt(1 + (f_lo / fr) ** (2 * ordem))
        if f_hi:
            g /= np.sqrt(1 + (fr / f_hi) ** (2 * ordem))
        return np.fft.irfft(X * g, len(sig))

    def ruido(n, f_lo, f_hi, ordem=2):
        s = filtro(rng.standard_normal(n), f_lo, f_hi, ordem)
        return s / (np.abs(s).max() + 1e-9)

    def soma(buf, sig, inicio_s, x=0.0, ganho=1.0):
        p = float(np.clip(x / 4.0, -0.6, 0.6))           # posição na tela -> esquerda/direita
        gl, gr = math.sqrt((1 - p) / 2), math.sqrt((1 + p) / 2)
        idx = (int(round(inicio_s * SR)) + np.arange(len(sig))) % N
        np.add.at(buf, (idx, 0), sig * ganho * gl)
        np.add.at(buf, (idx, 1), sig * ganho * gr)

    def seg(f):
        return (f - 1) / fps

    def tempo(d):
        return np.arange(int(d * SR)) / SR

    def tom(freqs):
        return np.sin(2 * np.pi * np.cumsum(freqs) / SR)

    # ---------------- motor (contínuo, periódico em DUR)
    # ronco de turbina: só ruído em camadas (sem nota musical), com "respiração" lenta
    motor = np.zeros((N, 2))
    for c in range(2):
        grave = ruido(N, 25, 160, ordem=3)                  # ronco de baixo
        medio = ruido(N, 180, 900)                          # rugido da turbina
        sopro = ruido(N, 2500, 9000)                        # ar passando
        resp = 1 + 0.25 * np.sin(2 * np.pi * 5 * t / DUR + c)   # o rugido oscila devagar
        motor[:, c] = 0.42 * grave + 0.16 * medio * resp + 0.03 * sopro
    sobe_desce = 1 + 0.12 * np.sin(2 * np.pi * 2 * t / DUR)   # acompanha o sobe-e-desce da nave
    motor = motor * sobe_desce[:, None]

    # ---------------- efeitos
    sfx = np.zeros((N, 2))
    abafa = np.ones(N)          # música abaixa nas explosões

    def explosao_som(f, forca, x):
        L = 1.5 + 0.9 * forca
        tt = tempo(L)
        n = len(tt)
        at = np.clip(tt / 0.004, 0, 1)
        boom = ruido(n, 20, 220) * np.exp(-tt / (0.30 * forca)) * at
        estalo = ruido(n, 900, 7000) * np.exp(-tt / 0.10) * at
        sub = tom(30 + 50 * np.exp(-tt * 3)) * np.exp(-tt / (0.45 * forca)) * at
        cauda = ruido(n, 60, 600) * np.exp(-tt / (0.8 * forca)) * 0.25
        soma(sfx, (0.9 * boom + 0.35 * estalo + 0.8 * sub + cauda) * (0.7 + 0.3 * forca), seg(f), x)
        idx = (int(round(seg(f) * SR)) + np.arange(n)) % N
        abafa[idx] = np.minimum(abafa[idx], 1 - 0.55 * np.exp(-tt / 0.7))

    def missil_som(f0, f1, x0, x1):
        d = (f1 - f0) / fps
        tt = tempo(d + 0.35)
        n = len(tt)
        env = np.clip(tt / 0.03, 0, 1) * np.clip((d + 0.35 - tt) / 0.35, 0, 1)
        k = np.clip(tt / d, 0, 1)
        sig = env * ((1 - k) * ruido(n, 2500, 9000) + (0.4 + 0.6 * k) * ruido(n, 500, 2500)) * 0.5
        sig += env * 0.05 * tom(900 - 400 * k)
        m = int(0.15 * SR)
        sig[:m] += 0.5 * np.sin(2 * np.pi * 90 * tt[:m]) * np.exp(-tt[:m] / 0.04)   # tranco do disparo
        soma(sfx, sig, seg(f0), (x0 + x1) / 2)

    def mergulho_som(f, x):
        d = 1.2
        tt = tempo(d)
        env = np.sin(np.pi * tt / d) ** 2
        sig = env * (0.3 * ruido(len(tt), 700, 4000) + 0.05 * tom(1500 - 900 * tt / d))
        soma(sfx, sig, seg(f), x)

    def queda_som(f0, f1, x):
        """Motor avariado caindo: rugido que engasga e vai ficando mais grave."""
        d = (f1 - f0) / fps
        tt = tempo(d)
        n = len(tt)
        k = tt / d
        engasgo = filtro(rng.standard_normal(n), None, 9)   # oscilação lenta e irregular
        engasgo = np.clip(0.55 + 1.6 * engasgo / (np.abs(engasgo).max() + 1e-9), 0.05, 1.2)
        rugido = (1 - k) * ruido(n, 400, 2600) + k * ruido(n, 120, 900)   # vai ficando grave
        env = np.clip(tt / 0.15, 0, 1) * np.clip((d - tt) / 0.08, 0, 1)
        estalos = filtro((rng.random(n) < 0.003) * rng.standard_normal(n), 1200, 6000)
        estalos /= np.abs(estalos).max() + 1e-9
        sig = env * (0.30 * rugido * engasgo + 0.10 * estalos)
        soma(sfx, sig, seg(f0), x)

    def impacto_som(f, x):
        """Jato batendo no chão: pancada, metal amassando, destroços e bola de fogo."""
        tt = tempo(2.6)
        n = len(tt)
        pancada = tom(32 + 60 * np.exp(-tt * 18)) * np.exp(-tt / 0.35)
        amassado = ruido(n, 200, 4000) * np.exp(-tt / 0.09)
        metal = np.zeros(n)
        for _ in range(9):                                     # ressonâncias de chapa (inarmônicas)
            fq = rng.uniform(260, 2800)
            metal += rng.uniform(0.4, 1.0) * np.sin(2 * np.pi * fq * tt + rng.random() * 6.28) \
                * np.exp(-tt / rng.uniform(0.12, 0.5))
        metal /= np.abs(metal).max() + 1e-9
        dens = 0.006 * np.exp(-tt / 0.55)                      # pedaços caindo, cada vez menos
        pedacos = filtro((rng.random(n) < dens) * rng.standard_normal(n), 700, 6500)
        pedacos /= np.abs(pedacos).max() + 1e-9
        rd = np.clip(tt - 0.1, 0, None)
        fogo = ruido(n, 70, 900) * np.clip(rd / 0.2, 0, 1) * np.exp(-rd / 0.9) * (tt > 0.1)
        sig = 0.9 * pancada + 0.45 * amassado + 0.30 * metal + 0.30 * pedacos * np.exp(-tt / 0.9) + 0.40 * fogo
        soma(sfx, sig, seg(f), x)

    def fogo_som(f0, f1, x):
        d = (f1 - f0) / fps + 1.0
        tt = tempo(d)
        n = len(tt)
        env = np.clip(tt / 0.3, 0, 1) * np.clip((d - tt) / 1.0, 0, 1)
        estalos = filtro((rng.random(n) < 0.002) * rng.standard_normal(n), 1000, 6000)
        estalos /= np.abs(estalos).max() + 1e-9
        sig = env * (0.25 * estalos + 0.12 * ruido(n, 80, 500))
        soma(sfx, sig, seg(f0), x)

    def rajada_som(f0, f1, x):
        """Canhão de jato: ~50 tiros/s viram um 'brrrt' contínuo, com estampido e eco."""
        d = (f1 - f0) / fps
        tt = tempo(d + 0.7)
        n = len(tt)
        porta = np.clip(tt / 0.008, 0, 1) * np.clip((d - tt) / 0.015, 0, 1)
        desde = (tt * 50.0 % 1.0) / 50.0                  # tempo desde o último disparo
        pulsos = np.exp(-desde / 0.0045) * porta
        zumbido = filtro(pulsos * ruido(n, 150, 7000), 40, 3500)
        zumbido /= np.abs(zumbido).max() + 1e-9
        grave = ruido(n, 50, 350) * porta                   # peso do canhão
        estampido = ruido(n, 900, 9000) * np.exp(-tt / 0.02)
        resto = np.clip(tt - d, 0, None)
        eco = ruido(n, 80, 900) * np.exp(-resto / 0.22) * (tt > d)
        sig = 0.75 * zumbido + 0.35 * grave + 0.45 * estampido + 0.22 * eco
        soma(sfx, sig, seg(f0), x, 0.8)

    def trovao_som(f, x):
        """Trovão perto: estalo seco do raio e depois um ronco grave que rola e vai sumindo."""
        tt = tempo(4.5)
        n = len(tt)
        at = np.clip(tt / 0.003, 0, 1)
        estalo = ruido(n, 1500, 10000) * np.exp(-tt / 0.05) * at            # "crack"
        rasgo = ruido(n, 250, 3500) * np.exp(-tt / 0.22) * at              # o ar rasgando
        # ronco: ruído grave com "rolagem" irregular (envelope lento aleatório)
        rola = np.abs(filtro(rng.standard_normal(n), None, 5))
        rola /= rola.max() + 1e-9
        rd = np.clip(tt - 0.12, 0, None)
        env_r = np.clip(rd / 0.35, 0, 1) * np.exp(-rd / 1.5) * (tt > 0.12)
        ronco = (ruido(n, 22, 140, ordem=3) + 0.5 * ruido(n, 90, 450)) * env_r * (0.45 + 0.8 * rola)
        sub = tom(38 + 12 * np.exp(-tt * 2)) * np.exp(-tt / 0.9) * np.clip(tt / 0.05, 0, 1)
        sig = 0.55 * estalo + 0.45 * rasgo + 0.95 * ronco + 0.35 * sub
        soma(sfx, sig, seg(f), x, 0.9)
        idx = (int(round(seg(f) * SR)) + np.arange(n)) % N
        abafa[idx] = np.minimum(abafa[idx], 1 - 0.45 * np.exp(-tt / 1.2))

    def vento_som(f0, f1, intens):
        """Tempestade de areia: uivo de vento que sobe e desce + chiado de areia."""
        d = (f1 - f0) / fps
        tt = tempo(d)
        n = len(tt)
        env = np.interp(tt, np.arange(len(intens)) / fps, intens)
        env *= np.clip(tt / 0.4, 0, 1) * np.clip((d - tt) / 0.4, 0, 1)
        rajada = filtro(rng.standard_normal(n), None, 1.5)
        rajada = 0.6 + 0.5 * rajada / (np.abs(rajada).max() + 1e-9)
        uivo = ruido(n, 280, 700, ordem=3) * (0.7 + 0.6 * rajada)
        assobio = ruido(n, 900, 1500, ordem=4) * np.clip(rajada - 0.6, 0, None)
        chiado = ruido(n, 3000, 9000) * 0.5
        grave = ruido(n, 40, 200)
        sig = env * (0.45 * uivo + 0.35 * assobio + 0.18 * chiado + 0.3 * grave)
        soma(sfx, sig, seg(f0), 0.0, 0.8)

    def erupcao_som(f, x):
        """Erupção: estrondo grave longo, rocha estalando e lava chiando."""
        tt = tempo(5.0)
        n = len(tt)
        at = np.clip(tt / 0.02, 0, 1)
        boom = ruido(n, 18, 160, ordem=3) * np.exp(-tt / 1.3) * at
        sub = tom(28 + 25 * np.exp(-tt * 1.5)) * np.exp(-tt / 1.6) * at
        estalos = filtro((rng.random(n) < 0.004 * np.exp(-tt / 1.5)) * rng.standard_normal(n), 600, 5000)
        estalos /= np.abs(estalos).max() + 1e-9
        chiado = ruido(n, 1500, 6000) * np.clip(tt / 0.5, 0, 1) * np.exp(-tt / 2.0)
        sig = 1.0 * boom + 0.7 * sub + 0.35 * estalos + 0.12 * chiado
        soma(sfx, sig, seg(f), x, 0.9)
        idx = (int(round(seg(f) * SR)) + np.arange(n)) % N
        abafa[idx] = np.minimum(abafa[idx], 1 - 0.5 * np.exp(-tt / 1.5))

    def avalanche_som(f0, f1, x):
        """Avalanche: ronco grave crescendo, neve chiando, blocos batendo."""
        d = (f1 - f0) / fps
        tt = tempo(d + 1.0)
        n = len(tt)
        env = np.clip(tt / (d * 0.5), 0, 1) * np.clip((d + 1.0 - tt) / 1.2, 0, 1)
        ronco = ruido(n, 30, 220, ordem=3)
        neve = ruido(n, 1200, 7000)
        blocos = filtro((rng.random(n) < 0.002) * rng.standard_normal(n), 100, 900)
        blocos /= np.abs(blocos).max() + 1e-9
        sig = env * (0.8 * ronco + 0.22 * neve + 0.35 * blocos)
        soma(sfx, sig, seg(f0), x, 0.9)

    for ev in SONS:
        tipo = ev[0]
        if tipo == 'vento':
            vento_som(*ev[1:])
        elif tipo == 'erupcao':
            erupcao_som(*ev[1:])
        elif tipo == 'avalanche':
            avalanche_som(*ev[1:])
        elif tipo == 'trovao':
            trovao_som(*ev[1:])
        elif tipo == 'rajada':
            rajada_som(*ev[1:])
        elif tipo == 'impacto':
            impacto_som(*ev[1:])
        elif tipo == 'explosao':
            explosao_som(ev[1], ev[2], ev[3])
        elif tipo == 'missil':
            missil_som(*ev[1:])
        elif tipo == 'mergulho':
            mergulho_som(*ev[1:])
        elif tipo == 'queda':
            queda_som(*ev[1:])
        elif tipo == 'fogo':
            fogo_som(*ev[1:])

    # ---------------- música: trilha de ação estilo cinema (cordas, ostinato, taikos, drone)
    musica = np.zeros((N, 2))
    n_bat = 4 * max(1, int(round(DUR * 85 / 60 / 4)))   # ~85 BPM, compassos inteiros (fecha o loop)
    bat = DUR / n_bat
    # Ré menor: Dm  Bb  Gm  A ... (o último compasso é sempre Lá maior, que "puxa" de volta pro Dm)
    base_prog = [(50, 'm'), (46, 'M'), (43, 'm'), (45, 'M')]
    base_mel = [69, 70, 67, 69]                # nota longa das cordas agudas em cada compasso
    prog = [base_prog[b % 4] for b in range(n_bat // 4)]
    melodia = [base_mel[b % 4] for b in range(n_bat // 4)]
    prog[-1], melodia[-1] = (45, 'M'), 69

    def hz(mn):
        return 440.0 * 2 ** ((mn - 69) / 12)

    def serra(f, tt, fase=0.0, harm=10):
        return sum((-1) ** (k + 1) * np.sin(2 * np.pi * k * f * tt + k * fase) / k for k in range(1, harm))

    def cordas(mn, ini, dur, vol, x=0.0, ataque=0.6, brilho=1800):
        """Naipe de cordas: 3 vozes levemente desafinadas, filtradas, entrada suave."""
        tt = tempo(dur)
        f = hz(mn)
        sig = sum(serra(f * 2 ** (d / 12), tt, rng.random() * 6.28) for d in (-0.12, 0.0, 0.11))
        sig = filtro(sig, 60, brilho)
        sig /= np.abs(sig).max() + 1e-9
        env = np.clip(tt / ataque, 0, 1) * np.clip((dur - tt) / min(0.7, dur * 0.4), 0, 1)
        soma(musica, sig * env * vol, ini, x)

    def ostinato(mn, ini, dur, vol):
        """Cordas graves curtas (o 'dun-dun-dun' de filme de ação)."""
        tt = tempo(dur)
        sig = filtro(serra(hz(mn), tt) + serra(hz(mn) * 1.003, tt, 1.0), 40, 1100)
        sig /= np.abs(sig).max() + 1e-9
        env = np.clip(tt / 0.006, 0, 1) * np.exp(-tt / (dur * 0.45))
        soma(musica, sig * env * vol, ini)

    def taiko(ini, vol, x=0.0):
        tt = tempo(1.0)
        corpo = tom(46 + 38 * np.exp(-tt * 22)) * np.exp(-tt / 0.30)
        couro = ruido(len(tt), 120, 1400) * np.exp(-tt / 0.035)
        soma(musica, (corpo + 0.45 * couro) * vol, ini, x)

    def chocalho(ini, vol):
        tt = tempo(0.08)
        soma(musica, ruido(len(tt), 4500, 10000) * np.exp(-tt / 0.018) * vol, ini, 1.2)

    # drone grave contínuo (Ré + Lá), afinado para fechar a volta sem estalo
    for mn, v in ((38, 0.10), (45, 0.05)):
        fq = round(hz(mn) * DUR) / DUR
        dr = filtro(serra(fq, t, 0.0, 6), 30, 400)
        dr /= np.abs(dr).max() + 1e-9
        dr *= 1 + 0.2 * np.sin(2 * np.pi * 4 * t / DUR)       # "respira"
        musica += (v * dr)[:, None]

    n_comp = n_bat // 4
    for b in range(n_comp):
        raiz, q = prog[b % len(prog)]
        t0 = b * 4 * bat
        acorde = [raiz, raiz + (3 if q == 'm' else 4), raiz + 7, raiz + 12]
        for i, mn in enumerate(acorde):                          # cordas (acorde), invadem o próximo compasso
            cordas(mn, t0, 4 * bat + 0.5, 0.05, x=(-1.2, 1.2, -0.6, 0.6)[i], ataque=0.8)
        cordas(melodia[b % len(melodia)], t0 + bat * 0.5, 3.5 * bat + 0.6, 0.035, x=0.4,
               ataque=1.0, brilho=3200)
        for k in range(16):                                      # ostinato em semicolcheias
            acento = (1.0, 0.45, 0.65, 0.45)[k % 4]
            ostinato(raiz - 12, t0 + k * bat / 4, bat * 0.3, 0.11 * acento)
            chocalho(t0 + k * bat / 4, 0.03 * acento)
        for pos, v in ((0.0, 0.75), (1.5, 0.45), (2.0, 0.6), (3.5, 0.4)):   # taikos
            taiko(t0 + pos * bat, v, x=-0.8 if pos % 1 else 0.3)

    # ---------------- reverberação (convolução circular: a cauda também dá a volta no loop)
    def reverb(buf, dur_r, mol):
        L = int(dur_r * SR)
        tt = np.arange(L) / SR
        out = np.zeros_like(buf)
        for c in range(2):
            ir = rng.standard_normal(L) * np.exp(-tt * 6.9 / dur_r)
            ir = filtro(ir, 200, 5000)
            ir /= np.sqrt((ir ** 2).sum()) + 1e-9
            irp = np.zeros(N)
            irp[:L] = ir
            out[:, c] = np.fft.irfft(np.fft.rfft(buf[:, c]) * np.fft.rfft(irp), N)
        return buf + mol * out

    musica = reverb(musica, 2.2, 0.45)
    sfx = reverb(sfx, 1.6, 0.30)

    # Camadas ambientais sintetizadas, ponderadas pelo bioma.
    if CONFIG["cinematic"] and CONFIG["weather"]:
        for k, nome in enumerate(ORDEM_BIOMAS):
            weight = np.maximum(0, np.cos(2*np.pi*(t/DUR-k/NB)))**4 if NB > 1 else np.ones(N)
            lo, hi = {"deserto":(350,2500),"floresta":(1200,7500),"neve":(180,1100),"vulcao":(35,220)}[nome]
            for c in range(2):
                sfx[:,c] += 0.10 * weight * ruido(N,lo,hi)
    # ---------------- mixagem
    mix = VOL_MOTOR * motor + VOL_EFEITOS * sfx + VOL_MUSICA * musica * abafa[:, None]
    mix /= np.abs(mix).max() + 1e-9
    mix = np.tanh(2.2 * mix) / np.tanh(2.2) * 0.9            # comprime: sobe o fundo, segura os picos
    with wave.open(caminho, 'wb') as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((mix * 32767).astype('<i2').tobytes())
    return caminho


def pasta_do_projeto():
    import os
    import tempfile
    if bpy.data.filepath:
        return os.path.dirname(bpy.data.filepath)
    return tempfile.gettempdir()


if SOM:
    import os
    caminho_som = os.path.join(pasta_do_projeto(), CONFIG["audio_filename"])
    try:
        gerar_som(caminho_som, cena.render.fps)
        se = cena.sequence_editor or cena.sequence_editor_create()
        faixas = getattr(se, "strips", None)
        if faixas is None:
            faixas = se.sequences
        for s in [s for s in faixas if s.name.startswith("Som")]:
            faixas.remove(s)
        faixas.new_sound("Som", caminho_som, 1, 1)
        try:
            cena.sync_mode = 'AUDIO_SYNC'      # Espaço toca com som, na velocidade certa
        except Exception:
            pass
        print("Som gerado:", caminho_som)
    except Exception as e:
        WARNINGS.append("Audio: " + str(e))
        print("Som não gerado:", e)

for area in bpy.context.screen.areas if bpy.context.screen else []:
    if area.type == 'VIEW_3D':
        for space in area.spaces:
            if space.type == 'VIEW_3D':
                space.shading.type = 'MATERIAL'
                space.region_3d.view_perspective = 'CAMERA'

# ---------------------------------------------------------------------
# ESTILO ILUSTRAÇÃO (NPR): sombra em "degraus", sombra puxando pro roxo,
# hachura tipo gravura e contorno fino. Mude ESTILO_DESENHO = False
# no topo para voltar ao visual 3D normal.
# ---------------------------------------------------------------------
TINTA_SOMBRA = "#9a78d0"    # cor que tinge as sombras
NAO_ESTILIZAR = {"Lampada", "Motor", "NaveChama", "LuzVermelha", "LuzVerde"} | NAO_ESTILIZAR_EXTRA

def estilizar(m):
    nt = m.node_tree
    pr = nt.nodes.get("Principled BSDF")
    out_old = nt.nodes.get("Material Output")
    if pr is None:
        return
    # de onde vem a cor base
    ent = pr.inputs["Base Color"]
    if ent.is_linked:
        cor_base = ent.links[0].from_socket
    else:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = ent.default_value
        cor_base = rgb.outputs[0]
    # coordenada da hachura (no terreno ela anda junto com o relevo)
    def nova_onda(vet):
        onda = nt.nodes.new("ShaderNodeTexWave")
        onda.wave_type = 'BANDS'
        onda.bands_direction = 'DIAGONAL'
        onda.inputs["Scale"].default_value = 16.0
        onda.inputs["Distortion"].default_value = 1.5
        onda.inputs["Detail"].default_value = 1.0
        nt.links.new(vet, onda.inputs["Vector"])
        return onda.outputs["Fac"]
    if m.name in ("Terreno", "Laterais"):
        # loop: hachura de duas cópias (coord_h e coord_h2) emendadas por "mist_h"
        a1 = nt.nodes.new("ShaderNodeAttribute"); a1.attribute_name = "coord_h"
        a2 = nt.nodes.new("ShaderNodeAttribute"); a2.attribute_name = "coord_h2"
        am = nt.nodes.new("ShaderNodeAttribute"); am.attribute_name = "mist_h"
        mxo = nt.nodes.new("ShaderNodeMix")
        mxo.data_type = 'FLOAT'
        nt.links.new(am.outputs["Fac"], mxo.inputs[0])
        nt.links.new(nova_onda(a1.outputs["Vector"]), mxo.inputs[2])
        nt.links.new(nova_onda(a2.outputs["Vector"]), mxo.inputs[3])
        fac_onda = mxo.outputs[0]
    else:
        tcn = nt.nodes.new("ShaderNodeTexCoord")
        fac_onda = nova_onda(tcn.outputs["Object"])
    hach = nt.nodes.new("ShaderNodeValToRGB")
    hach.color_ramp.interpolation = 'CONSTANT'
    hach.color_ramp.elements[0].position = 0.0
    hach.color_ramp.elements[0].color = (1, 1, 1, 1) if PIXEL_ART else (0.6, 0.6, 0.6, 1)
    hach.color_ramp.elements[1].position = 0.2
    hach.color_ramp.elements[1].color = (1, 1, 1, 1)
    nt.links.new(fac_onda, hach.inputs[0])
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = 'RGBA'
    mul.blend_type = 'MULTIPLY'
    mul.inputs[0].default_value = 1.0
    nt.links.new(cor_base, mul.inputs[6])
    nt.links.new(hach.outputs["Color"], mul.inputs[7])
    cor_h = mul.outputs[2]
    # cor da sombra = cor base tingida de roxo
    somb = nt.nodes.new("ShaderNodeMix")
    somb.data_type = 'RGBA'
    somb.blend_type = 'MULTIPLY'
    somb.inputs[0].default_value = 1.0
    nt.links.new(cor_h, somb.inputs[6])
    somb.inputs[7].default_value = rgba(TINTA_SOMBRA)
    cor_s = somb.outputs[2]

    # --- caminho EEVEE: Shader to RGB em degraus
    dif = nt.nodes.new("ShaderNodeBsdfDiffuse")
    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    nt.links.new(dif.outputs[0], s2r.inputs[0])
    bw = nt.nodes.new("ShaderNodeRGBToBW")
    nt.links.new(s2r.outputs["Color"], bw.inputs[0])
    deg = nt.nodes.new("ShaderNodeValToRGB")
    deg.color_ramp.interpolation = 'CONSTANT'
    deg.color_ramp.elements[0].position = 0.0
    deg.color_ramp.elements[0].color = (0, 0, 0, 1)
    deg.color_ramp.elements[1].position = 0.12
    deg.color_ramp.elements[1].color = (0.55, 0.55, 0.55, 1)
    e3 = deg.color_ramp.elements.new(0.45)
    e3.color = (1, 1, 1, 1)
    nt.links.new(bw.outputs[0], deg.inputs[0])
    mixe = nt.nodes.new("ShaderNodeMix")
    mixe.data_type = 'RGBA'
    nt.links.new(deg.outputs["Color"], mixe.inputs[0])
    nt.links.new(cor_s, mixe.inputs[6])
    nt.links.new(cor_h, mixe.inputs[7])
    cor_final = mixe.outputs[2]
    if DIA_NOITE:
        # "tinta_luz" é uma propriedade da cena animada pelo ciclo de dia e noite
        at_l = nt.nodes.new("ShaderNodeAttribute")
        at_l.attribute_type = 'VIEW_LAYER'
        at_l.attribute_name = "tinta_luz"
        mt = nt.nodes.new("ShaderNodeMix")
        mt.data_type = 'RGBA'
        mt.blend_type = 'MULTIPLY'
        mt.inputs[0].default_value = 1.0
        nt.links.new(cor_final, mt.inputs[6])
        nt.links.new(at_l.outputs["Color"], mt.inputs[7])
        cor_final = mt.outputs[2]
    br = nt.nodes.get("Brilho")
    if br is not None:
        # luz própria (lava): somada depois da tinta, então brilha igual de dia e de noite
        ad = nt.nodes.new("ShaderNodeMix")
        ad.data_type = 'RGBA'
        ad.blend_type = 'ADD'
        ad.inputs[0].default_value = 1.0
        nt.links.new(cor_final, ad.inputs[6])
        nt.links.new(br.outputs[0], ad.inputs[7])
        cor_final = ad.outputs[2]
    emi_e = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(cor_final, emi_e.inputs["Color"])
    out_e = nt.nodes.new("ShaderNodeOutputMaterial")
    out_e.target = 'EEVEE'
    nt.links.new(emi_e.outputs[0], out_e.inputs["Surface"])

    # --- caminho Cycles: Toon BSDF + sombra roxa
    toon = nt.nodes.new("ShaderNodeBsdfToon")
    toon.component = 'DIFFUSE'
    toon.inputs["Size"].default_value = 0.95
    toon.inputs["Smooth"].default_value = 0.06
    nt.links.new(cor_h, toon.inputs["Color"])
    emi_c = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(cor_s, emi_c.inputs["Color"])
    emi_c.inputs["Strength"].default_value = 0.65
    add = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(toon.outputs[0], add.inputs[0])
    nt.links.new(emi_c.outputs[0], add.inputs[1])
    out_c = nt.nodes.new("ShaderNodeOutputMaterial")
    out_c.target = 'CYCLES'
    nt.links.new(add.outputs[0], out_c.inputs["Surface"])
    if out_old:
        nt.nodes.remove(out_old)

if ESTILO_DESENHO:
    for m in [m for m in bpy.data.materials if m not in MATERIAIS_ANTERIORES]:
        if m.use_nodes and m.name.split(".")[0] not in NAO_ESTILIZAR:
            estilizar(m)
    # contorno fino (Freestyle)
    try:
        cena_ = bpy.context.scene
        cena_.render.use_freestyle = PERFIL not in ("PREVIEW", "RAPIDA") and not PIXEL_ART and not NEON   # RAPIDA/pixel/neon: contorno no compositor
        cena_.render.line_thickness_mode = 'ABSOLUTE'
        cena_.render.line_thickness = 1.0
        vl = cena_.view_layers[0]
        vl.use_freestyle = True
        fs = vl.freestyle_settings
        ls = fs.linesets[0] if len(fs.linesets) else fs.linesets.new("Contorno")
        ls.select_silhouette = True
        ls.select_border = True
        ls.select_crease = False
        ls.linestyle.color = hexrgb("#2b1236")
        ls.linestyle.thickness = 1.3
        col_sc = COL_CONTORNO
        if col_sc is not None:                      # chuva etc. ficam sem contorno
            ls.select_by_collection = True
            ls.collection = col_sc
            ls.collection_negation = 'EXCLUSIVE'
    except Exception as e:
        WARNINGS.append("Freestyle: " + str(e))
        print("Freestyle unavailable:", e)

if CONFIG["cinematic"]:
    try:
        from pathlib import Path
        exec(compile(Path(__file__).with_name("cinematic.py").read_text(encoding="utf-8"), "cinematic.py", "exec"), globals())
    except Exception as exc:
        import traceback
        traceback.print_exc()
        WARNINGS.append("Cinematic: " + str(exc))

# ---------------------------------------------------------------------
# CONTORNO RÁPIDO (qualidade "Alta rápida"): em vez do Freestyle (que traça
# linhas na geometria e leva ~13 s por quadro), as linhas saem no compositor,
# onde há salto de PROFUNDIDADE entre objetos. A profundidade vem de uma 2ª
# camada de render leve (1 amostra) sem a coleção SemContorno (chuva, cachoeira,
# partículas), igual ao que o Freestyle ignorava.
# ---------------------------------------------------------------------
CONTORNO_LIMIAR = (0.22, 0.55)        # força do salto de profundidade que vira linha

def contorno_rapido():
    cena_ = bpy.context.scene
    if not hasattr(cena_, 'compositing_node_group'):
        WARNINGS.append('Fast outlines need Blender 5.x (use High quality).')
        return
    vl_c = cena_.view_layers.get('Contorno') or cena_.view_layers.new('Contorno')
    vl_c.use_pass_z = True
    vl_c.use_freestyle = False
    try:
        vl_c.samples = 1
    except Exception:
        pass
    for lc in vl_c.layer_collection.children:
        if lc.collection == COL_CONTORNO:
            lc.exclude = True
    tree = cena_.compositing_node_group
    if tree is None:
        tree = bpy.data.node_groups.new('Diorama Contorno', 'CompositorNodeTree')
        tree.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
        rl0 = tree.nodes.new('CompositorNodeRLayers')
        saida = tree.nodes.new('NodeGroupOutput')
        tree.links.new(rl0.outputs['Image'], saida.inputs[0])
        cena_.compositing_node_group = tree
    nodes, links = tree.nodes, tree.links
    saida = next(n for n in nodes if n.bl_idname == 'NodeGroupOutput')
    for rl0 in [n for n in nodes if n.bl_idname == 'CompositorNodeRLayers']:
        rl0.layer = cena_.view_layers[0].name
    entrada = saida.inputs[0].links[0].from_socket          # imagem final atual (com brilho, se houver)
    rl = nodes.new('CompositorNodeRLayers')
    rl.layer = 'Contorno'
    # profundidade limitada (o fundo infinito vira 60) -> Sobel -> linha
    lim = nodes.new('ShaderNodeMath'); lim.operation = 'MINIMUM'; lim.inputs[1].default_value = 60.0
    links.new(rl.outputs['Depth'], lim.inputs[0])
    sob = nodes.new('CompositorNodeFilter')
    try:
        sob.inputs['Type'].default_value = 'Sobel'
    except Exception:
        try:
            sob.filter_type = 'SOBEL'
        except Exception:
            pass
    links.new(lim.outputs[0], sob.inputs['Image'])
    sep = nodes.new('CompositorNodeSeparateColor')
    links.new(sob.outputs['Image'], sep.inputs['Image'])
    lin = nodes.new('ShaderNodeMapRange')
    lin.clamp = True
    lin.inputs['From Min'].default_value, lin.inputs['From Max'].default_value = CONTORNO_LIMIAR
    lin.inputs['To Min'].default_value, lin.inputs['To Max'].default_value = 0.0, 0.92
    links.new(sep.outputs['Red'], lin.inputs['Value'])
    cor = nodes.new('CompositorNodeRGB')
    cor.outputs[0].default_value = (*hexrgb('#2b1236'), 1.0)
    mix = nodes.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    links.new(lin.outputs['Result'], mix.inputs[0])
    links.new(entrada, mix.inputs[6])
    links.new(cor.outputs[0], mix.inputs[7])
    links.new(mix.outputs[2], saida.inputs[0])

if ESTILO_DESENHO and PERFIL == "RAPIDA" and not PIXEL_ART and not NEON:
    try:
        contorno_rapido()
    except Exception as e:
        import traceback
        traceback.print_exc()
        WARNINGS.append("Fast outlines: " + str(e))

# ---------------------------------------------------------------------
# PIXEL ART estilo arcade (V7.9): a imagem é reduzida para a resolução da
# "arte" (1080/PIXEL_TAM), ganha contorno escuro de 1 pixel onde há salto de
# profundidade (o lado da frente é que leva a linha), cores mais saturadas e
# paleta reduzida, e volta a 1080 sem suavizar (vizinho mais próximo).
# ---------------------------------------------------------------------
PIXEL_TAM = 4            # 1080 / 4 = 270 pixels de arte. Maior = mais pixelado
PIXEL_CORES = 10         # níveis por canal de cor (em gama). Menor = paleta mais pobre
PIXEL_SATURACAO = 1.25   # cores mais vivas
PIXEL_CONTORNO = False   # True = contorno escuro de 1 pixel em volta de tudo
PIXEL_LINHA = "#1c0f14"  # cor do contorno
PIXEL_LEVANTA = ("#3b2457", 0.14)   # sombras puxam para esta cor (sem preto chapado)
PIXEL_LIMIAR = 0.35      # salto de profundidade (em unidades) que vira contorno

def pixel_art():
    cena_ = bpy.context.scene
    if not hasattr(cena_, "compositing_node_group"):
        WARNINGS.append("Pixel art needs Blender 5.x.")
        return
    tree = cena_.compositing_node_group
    if tree is None:
        tree = bpy.data.node_groups.new("Diorama Pixel", "CompositorNodeTree")
        tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        rl0 = tree.nodes.new("CompositorNodeRLayers")
        saida = tree.nodes.new("NodeGroupOutput")
        tree.links.new(rl0.outputs["Image"], saida.inputs[0])
        cena_.compositing_node_group = tree
    nodes, links = tree.nodes, tree.links
    saida = next(n for n in nodes if n.bl_idname == "NodeGroupOutput")
    entrada = saida.inputs[0].links[0].from_socket
    escala = cena_.render.resolution_percentage / 100.0 * cena_.render.resolution_y / 1080.0
    tam = max(2, round(PIXEL_TAM * escala))

    def reduz(sock):
        """média de cada bloco tam x tam e um pixel por bloco"""
        px = nodes.new("CompositorNodePixelate"); px.inputs["Size"].default_value = tam
        links.new(sock, px.inputs[0])
        sc = nodes.new("CompositorNodeScale")
        sc.inputs["Type"].default_value = "Relative"
        sc.inputs["X"].default_value = sc.inputs["Y"].default_value = 1.0 / tam
        sc.inputs["Interpolation"].default_value = "Nearest"
        links.new(px.outputs[0], sc.inputs[0])
        return sc.outputs[0]

    img = reduz(entrada)

    img_final = img
    if PIXEL_CONTORNO:
        # contorno de 1 pixel: Laplace da profundidade em baixa resolução.
        # Rampa (encosta) dá zero; salto dá valor forte, negativo no lado da frente.
        vl_c = cena_.view_layers.get("Contorno") or cena_.view_layers.new("Contorno")
        vl_c.use_pass_z = True
        vl_c.use_freestyle = False
        try:
            vl_c.samples = 1
        except Exception:
            pass
        for lc in vl_c.layer_collection.children:
            if lc.collection == COL_CONTORNO:
                lc.exclude = True
        for rl0 in [n for n in nodes if n.bl_idname == "CompositorNodeRLayers"]:
            rl0.layer = cena_.view_layers[0].name
        rl = nodes.new("CompositorNodeRLayers"); rl.layer = "Contorno"
        lim = nodes.new("ShaderNodeMath"); lim.operation = "MINIMUM"; lim.inputs[1].default_value = 60.0
        links.new(rl.outputs["Depth"], lim.inputs[0])
        prof = reduz(lim.outputs[0])
        lap = nodes.new("CompositorNodeFilter")
        lap.inputs["Type"].default_value = "Laplace"
        links.new(prof, lap.inputs["Image"])
        sep = nodes.new("CompositorNodeSeparateColor")
        links.new(lap.outputs["Image"], sep.inputs["Image"])
        neg = nodes.new("ShaderNodeMath"); neg.operation = "GREATER_THAN"; neg.inputs[1].default_value = PIXEL_LIMIAR
        links.new(sep.outputs["Red"], neg.inputs[0])
        cor = nodes.new("CompositorNodeRGB")
        cor.outputs[0].default_value = (*hexrgb(PIXEL_LINHA), 1.0)
        mix = nodes.new("ShaderNodeMix"); mix.data_type = "RGBA"
        links.new(neg.outputs[0], mix.inputs[0])
        links.new(img, mix.inputs[6])
        links.new(cor.outputs[0], mix.inputs[7])
        img_final = mix.outputs[2]

    # cores vivas + paleta reduzida (em gama, senão os escuros viram preto)
    hs = nodes.new("CompositorNodeHueSat")
    hs.inputs["Saturation"].default_value = PIXEL_SATURACAO
    links.new(img_final, hs.inputs["Image"])
    g1 = nodes.new("ShaderNodeGamma"); g1.inputs["Gamma"].default_value = 1 / 2.2
    pos = nodes.new("CompositorNodePosterize"); pos.inputs["Steps"].default_value = PIXEL_CORES
    g2 = nodes.new("ShaderNodeGamma"); g2.inputs["Gamma"].default_value = 2.2
    links.new(hs.outputs[0], g1.inputs[0])
    lev_c = nodes.new("CompositorNodeRGB")
    lev_c.outputs[0].default_value = (*hexrgb(PIXEL_LEVANTA[0]), 1.0)
    lev = nodes.new("ShaderNodeMix"); lev.data_type = "RGBA"; lev.blend_type = "LIGHTEN"
    lev.inputs[0].default_value = 1.0
    links.new(g1.outputs[0], lev.inputs[6]); links.new(lev_c.outputs[0], lev.inputs[7])
    lev2 = nodes.new("ShaderNodeMix"); lev2.data_type = "RGBA"
    lev2.inputs[0].default_value = PIXEL_LEVANTA[1]
    links.new(lev.outputs[2], lev2.inputs[6]); links.new(lev_c.outputs[0], lev2.inputs[7])
    links.new(lev2.outputs[2], pos.inputs[0])
    links.new(pos.outputs[0], g2.inputs[0])

    # de volta a 1080, sem suavizar
    up = nodes.new("CompositorNodeScale")
    up.inputs["Type"].default_value = "Relative"
    up.inputs["X"].default_value = up.inputs["Y"].default_value = float(tam)
    up.inputs["Interpolation"].default_value = "Nearest"
    links.new(g2.outputs[0], up.inputs[0])
    links.new(up.outputs[0], saida.inputs[0])
    cena_.render.filter_size = 0.5

if PIXEL_ART:
    try:
        pixel_art()
    except Exception as e:
        import traceback
        traceback.print_exc()
        WARNINGS.append("Pixel art: " + str(e))

# ---------------------------------------------------------------------
# NEON (V8.0): a cena fica quase preta e as bordas de tudo acendem em neon,
# ciano onde a cena é clara (nuvens, neve, água) e rosa onde é escura
# (montanhas, árvores), com brilho forte. As bordas vêm dos saltos de
# profundidade (camada "Contorno", leve), então o render é rápido.
# ---------------------------------------------------------------------
NEON_ROSA = "#ff2bd6"
NEON_CIANO = "#2ef2ff"
NEON_FUNDO = ("#2a1450", "#0d0620", 0.55)   # tinta da cena, cor do escuro, quanto escurece
NEON_LIMIAR = (0.12, 0.35)                  # salto de profundidade que vira linha
NEON_INTENSIDADE = 3.0                      # quanto a linha brilha

def neon():
    cena_ = bpy.context.scene
    if not hasattr(cena_, "compositing_node_group"):
        WARNINGS.append("Neon needs Blender 5.x.")
        return
    tree = cena_.compositing_node_group
    if tree is None:
        tree = bpy.data.node_groups.new("Diorama Neon", "CompositorNodeTree")
        tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
        cena_.compositing_node_group = tree
    N, L = tree.nodes, tree.links
    for n in list(N):
        N.remove(n)
    vl_c = cena_.view_layers.get("Contorno") or cena_.view_layers.new("Contorno")
    vl_c.use_pass_z = True
    vl_c.use_freestyle = False
    try:
        vl_c.samples = 1
    except Exception:
        pass
    for lc in vl_c.layer_collection.children:
        if lc.collection == COL_CONTORNO:
            lc.exclude = True
    rl = N.new("CompositorNodeRLayers"); rl.layer = cena_.view_layers[0].name
    rc = N.new("CompositorNodeRLayers"); rc.layer = "Contorno"
    out = N.new("NodeGroupOutput")

    def cor(h):
        c = N.new("CompositorNodeRGB"); c.outputs[0].default_value = (*hexrgb(h), 1.0); return c.outputs[0]

    def mix(fac, a, b, tipo="MIX"):
        m = N.new("ShaderNodeMix"); m.data_type = "RGBA"; m.blend_type = tipo
        if isinstance(fac, float):
            m.inputs[0].default_value = fac
        else:
            L.new(fac, m.inputs[0])
        L.new(a, m.inputs[6]); L.new(b, m.inputs[7]); return m.outputs[2]

    img = rl.outputs["Image"]
    escuro = mix(1.0, img, cor(NEON_FUNDO[0]), "MULTIPLY")
    escuro = mix(NEON_FUNDO[2], escuro, cor(NEON_FUNDO[1]))
    # linhas
    lim = N.new("ShaderNodeMath"); lim.operation = "MINIMUM"; lim.inputs[1].default_value = 60.0
    L.new(rc.outputs["Depth"], lim.inputs[0])
    sob = N.new("CompositorNodeFilter"); sob.inputs["Type"].default_value = "Sobel"
    L.new(lim.outputs[0], sob.inputs["Image"])
    sep = N.new("CompositorNodeSeparateColor"); L.new(sob.outputs["Image"], sep.inputs["Image"])
    lin = N.new("ShaderNodeMapRange"); lin.clamp = True
    lin.inputs["From Min"].default_value, lin.inputs["From Max"].default_value = NEON_LIMIAR
    L.new(sep.outputs["Red"], lin.inputs["Value"])
    # cor da linha: claro -> ciano, escuro -> rosa
    bw = N.new("CompositorNodeRGBToBW"); L.new(img, bw.inputs[0])
    cor_lin = mix(bw.outputs[0], cor(NEON_ROSA), cor(NEON_CIANO))
    forte = N.new("ShaderNodeMix"); forte.data_type = "RGBA"; forte.blend_type = "MULTIPLY"
    forte.inputs[0].default_value = 1.0
    L.new(cor_lin, forte.inputs[6])
    forte.inputs[7].default_value = (NEON_INTENSIDADE, NEON_INTENSIDADE, NEON_INTENSIDADE, 1)
    res = mix(lin.outputs["Result"], escuro, forte.outputs[2])
    g = N.new("CompositorNodeGlare")
    for k, v in (("Type", "Fog Glow"), ("Threshold", 0.5), ("Strength", 1.0), ("Size", 0.8)):
        try:
            g.inputs[k].default_value = v
        except Exception:
            pass
    L.new(res, g.inputs["Image"])
    L.new(g.outputs["Image"], out.inputs[0])

if NEON:
    try:
        neon()
    except Exception as e:
        import traceback
        traceback.print_exc()
        WARNINGS.append("Neon: " + str(e))
print("Shared meshes:", len(_CACHE_MALHAS))
cena.frame_set(1)
bpy.ops.object.select_all(action='DESELECT')
print("Procedural diorama ready! Space = play, F12 = image, Ctrl+F12 = video.")
