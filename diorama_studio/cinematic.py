# Executado no namespace do motor, depois da estilização NPR.
from mathutils import Vector
import math
rng_art = random.Random(CONFIG['seed'] + 400)

def art_weight(nome, f, y=0):
    if nome not in ORDEM_BIOMAS: return 0.0
    if NB == 1: return 1.0
    vals=[]
    for k in range(NB):
        v=(0.5+0.5*math.cos(OMEGA*(f-1)+2*math.pi*y/VOLTA-2*math.pi*k/NB)-LIM_A)/(LIM_B-LIM_A)
        v=max(0,min(1,v)); vals.append(v*v*(3-2*v))
    return vals[ORDEM_BIOMAS.index(nome)]/max(sum(vals),1e-9)

# Luzes de preenchimento independentes do sol e dos relampagos existentes.
colors={'deserto':'#ffad65','floresta':'#76d6b0','neve':'#a9dfff','vulcao':'#ff5528'}
for name, loc, power, size in [('Recorte',(3,4,5),420,4),('Preenchimento',(-4,-2,4),180,5)]:
    ld=bpy.data.lights.new('Cinema '+name,'AREA'); ld.shape='DISK'; ld.size=size
    ob=bpy.data.objects.new(ld.name,ld); cena.collection.objects.link(ob); ob.location=loc
    ob.rotation_euler=(-ob.location).to_track_quat('-Z','Y').to_euler()
    for f in list(range(1,FRAMES+1,6))+[FRAMES+1]:
        w=[art_weight(n,f) for n in ORDEM_BIOMAS]
        ld.color=tuple(sum(v*hexrgb(colors[n])[i] for n,v in zip(ORDEM_BIOMAS,w)) for i in range(3))
        ld.energy=power*(0.75+0.25*math.cos(OMEGA*(f-1))) if DIA_NOITE else power
        ld.keyframe_insert('color',frame=f); ld.keyframe_insert('energy',frame=f)
# Camera: arco suave e aproximacao nos impactos, preservando o tremor original.
for f in list(range(1,FRAMES+1,3))+[FRAMES+1]:
    t=OMEGA*(f-1); a=az+0.035*math.sin(t); h=el+0.025*math.sin(2*t)
    cam.location=(dist*math.sin(h)*math.sin(a),-dist*math.sin(h)*math.cos(a),alvo[2]+dist*math.cos(h))
    cam.rotation_euler=(Vector(alvo)-cam.location).to_track_quat('-Z','Y').to_euler()
    pulse=max([math.exp(-((f-q)/8)**2) for q,_ in IMPACTOS]+[0])
    cam.data.ortho_scale=11.2-0.22*math.sin(t)**2-0.32*pulse
    for prop in ('location','rotation_euler'): cam.keyframe_insert(prop,frame=f)
    cam.data.keyframe_insert('ortho_scale',frame=f)
# Particulas decorativas por bioma, com malhas compartilhadas e envelopes suaves.
for nome, cor, emission in [('deserto','#e9ad78',0),('floresta','#b7e8cc',0.15),('neve','#d5efff',0.35),('vulcao','#ff742c',3)]:
    if nome not in ORDEM_BIOMAS or not CONFIG['weather']: continue
    mat,_,_=novo_mat('Cinema '+nome,cor,emit=emission)
    count=12 if PERFIL=='PREVIEW' else 32
    for j in range(count):
        f=rng_art.randrange(1,FRAMES+1); y=rng_art.uniform(-2.5,2.5)
        w=art_weight(nome,f,y)
        if w<0.25: continue
        x=curva_canion(y+VELOC*(f-1))+rng_art.uniform(-0.5,0.5)
        z=rng_art.uniform(0.15,0.8); p0=Vector((x,y,z)); life=rng_art.randrange(12,28)
        p1=p0+Vector((rng_art.uniform(-0.4,0.4),-0.65,0.35 if nome=='vulcao' else -0.12))
        r=rng_art.uniform(0.012,0.045)*w
        particula(mat,f,f+life,p0,p1,0,0,r)
# Trilhas estilizadas e faiscas luminosas decorativas, sem alterar a logica do combate.
trail,_,_=novo_mat('Cinema Condensacao','#d9f4ff',emit=0.25)
flare,_,_=novo_mat('Cinema Faisca','#ffcf76',emit=7)
for f in range(1,FRAMES+1,5):
    if art_weight('neve',f,NAVE_Y)<0.35: continue
    loc,rot=NAVE_POSE[f]
    for side in (-1,1):
        p0=Vector(loc)+Euler(rot).to_matrix()@Vector((0.05,side*0.38,0))
        particula(trail,f,f+12,p0,p0+Vector((0,-0.65,0.03)),0.018,0,0.028)
for fe,ft,fh in COMBATES:
    for j in range(6):
        f=ft+j*2; p0=pos_inimigo(f,fe)
        p1=p0+Vector((rng_art.uniform(-0.6,0.6),-0.7,-0.2))
        particula(flare,f,f+12,p0,p1,0.025,0,0.04)
# Compositor: brilho optico, quando a API de compositor da versao permite.
# Só o que é muito claro brilha (fogo, lava, raio, motores): o resto do desenho fica nítido.
def _ajusta_glare(glow):
    valores = {'Type': ('Fog Glow', 'FOG_GLOW'), 'Threshold': (0.85,), 'Strength': (0.85,), 'Size': (0.8, 8),
               'Quality': ('Medium', 'MEDIUM')}
    for nome, tentativas in valores.items():
        ent = glow.inputs.get(nome)
        for v in tentativas:
            try:
                if ent is not None:
                    ent.default_value = v
                elif nome == 'Type':
                    glow.glare_type = v
                elif nome == 'Threshold':
                    glow.threshold = v
                break
            except Exception:
                continue
try:
    if hasattr(cena, 'compositing_node_group'):          # Blender 5.x: compositor é um grupo de nós
        tree = bpy.data.node_groups.new('Diorama Brilho', 'CompositorNodeTree')
        tree.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
        rl = tree.nodes.new('CompositorNodeRLayers')
        glow = tree.nodes.new('CompositorNodeGlare')
        saida = tree.nodes.new('NodeGroupOutput')
        _ajusta_glare(glow)
        tree.links.new(rl.outputs['Image'], glow.inputs['Image'])
        tree.links.new(glow.outputs['Image'], saida.inputs[0])
        cena.compositing_node_group = tree
    else:                                                  # Blender 4.x
        cena.use_nodes = True
        tree = cena.node_tree
        nodes = tree.nodes; links = tree.links
        rl = nodes.new('CompositorNodeRLayers'); glow = nodes.new('CompositorNodeGlare')
        _ajusta_glare(glow)
        comp = next((n for n in nodes if n.type == 'COMPOSITE'), None) or nodes.new('CompositorNodeComposite')
        links.new(rl.outputs['Image'], glow.inputs['Image']); links.new(glow.outputs['Image'], comp.inputs['Image'])
except Exception as exc:
    WARNINGS.append('Brilho compositor indisponivel: ' + str(exc))
