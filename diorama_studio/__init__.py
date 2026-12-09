bl_info = {"name": "Diorama Studio", "author": "Filipe Carvalho / OpenAI", "version": (8, 2, 0), "blender": (4, 2, 0), "location": "View3D > Sidebar > Diorama", "description": "Procedural animated diorama generator", "category": "Animation"}

import bpy
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty
from pathlib import Path
import random
import uuid
import traceback

class DioramaSettings(bpy.types.PropertyGroup):
    duration: IntProperty(name="Duration (s)", default=16, min=16, max=60)
    speed: FloatProperty(name="Speed / frame", default=0.06, min=0.01, max=0.12, precision=3)
    height: FloatProperty(name="Mountain height", default=2.6, min=0.5, max=5.0)
    quality: EnumProperty(name="Quality", items=[('PREVIEW','Preview','540 px, no outlines (fast, for testing)'),('RAPIDA','Fast high','1080 px with light outlines: much faster than High'),('FINAL','High','1080 px with Freestyle outlines (slow)'),('ULTRA','Ultra','1080 px, denser mesh (slowest)')], default='FINAL')
    seed: IntProperty(name="Seed", default=3, min=0)
    deserto: BoolProperty(name="Desert", default=True)
    floresta: BoolProperty(name="Forest", default=True)
    neve: BoolProperty(name="Snow", default=True)
    vulcao: BoolProperty(name="Volcano", default=True)
    combat: BoolProperty(name="Aerial combat", default=True)
    weather: BoolProperty(name="Dynamic weather", default=True)
    daynight: BoolProperty(name="Day and night", default=True)
    cinematic: BoolProperty(name="Cinematic direction", default=True)
    audio: BoolProperty(name="Procedural audio", default=True)
    style: EnumProperty(name="Style", items=[('NORMAL','Low poly','Hand-drawn 3D look (the original)'),('PIXEL','Pixel art','Chunky arcade pixels, vivid colors (fast render)'),('NEON','Neon','Dark scene with edges lit up in pink and cyan neon (fast render)')], default='NORMAL')

def limpar_sons_antigos():
    """Apaga os WAVs que o próprio add-on gerou antes (diorama_som_*.wav) e que nenhuma cena usa mais."""
    import os, glob, tempfile
    pasta = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else tempfile.gettempdir()
    usados = {os.path.normcase(os.path.abspath(bpy.path.abspath(s.filepath))) for s in bpy.data.sounds}
    apagados = 0
    for arq in glob.glob(os.path.join(pasta, 'diorama_som_*.wav')):
        if os.path.normcase(os.path.abspath(arq)) not in usados:
            try:
                os.remove(arq)
                apagados += 1
            except OSError:
                pass
    return apagados


def checar_colisao_cena(scene, passo=1, progresso=None):
    """Nave e inimigos x terreno (com a resolução do render). Devolve (menor folga, quadro, quadros com batida)."""
    from mathutils.bvhtree import BVHTree
    base = lambda o: o.name.split('.')[0]                  # "Terreno.001" na 2ª cena gerada etc.
    terreno = next((o for o in scene.objects if base(o) == 'Terreno'), None)
    if terreno is None:
        raise RuntimeError('This scene has no diorama terrain.')
    mod = terreno.modifiers.get('Relevo')
    ident = None
    if mod and mod.node_group:
        ident = next((i.identifier for i in mod.node_group.interface.items_tree
                      if getattr(i, 'name', '') == 'Detalhe Total'), None)

    def detalhe(v):
        if ident is None:
            return
        novo = getattr(getattr(mod, 'properties', None), 'inputs', None)
        if novo is not None and hasattr(novo, ident):
            getattr(novo, ident).value = v
        else:
            mod[ident] = v

    def bvh(obj, dg):
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        vs = [ev.matrix_world @ v.co for v in me.vertices]
        b = BVHTree.FromPolygons(vs, [tuple(p.vertices) for p in me.polygons], all_triangles=False)
        ev.to_mesh_clear()
        return b, vs

    avioes = [o for o in scene.objects if o.type == 'EMPTY' and (base(o) == 'Nave' or base(o).startswith('Inimigo'))]
    pecas = {a.name: [p for p in a.children_recursive if p.type == 'MESH'] for a in avioes}
    combates = [tuple(c) for c in scene.get('diorama_combates', [])]
    quadro_antigo = scene.frame_current
    folga, q_folga, batidas = 1e9, None, []
    detalhe(1.0)
    try:
        quadros = list(range(scene.frame_start, scene.frame_end + 1, passo))
        for k, f in enumerate(quadros):
            scene.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            bt, _ = bvh(terreno, dg)
            bateu = False
            for a in avioes:
                if a.scale.length < 1e-3:                    # escondido (fora do combate)
                    continue
                if base(a).startswith('Inimigo'):
                    # inimigo só conta enquanto voa: depois do acerto ele cai e bate no chão de propósito
                    try:
                        fe, _, fh = combates[int(base(a)[7:]) - 1]
                    except (ValueError, IndexError):
                        continue
                    if not (fe <= f <= fh):
                        continue
                for p in pecas[a.name]:
                    bp, vs = bvh(p, dg)
                    if bt.overlap(bp):
                        bateu = True
                    for v in vs[::2]:
                        r = bt.find_nearest(v)
                        if r[0] is not None and r[3] < folga:
                            folga, q_folga = r[3], f
            if bateu:
                batidas.append(f)
            if progresso:
                progresso(k / max(1, len(quadros)))
    finally:
        detalhe(0.0)
        scene.frame_set(quadro_antigo)
    return folga, q_folga, batidas



# ---------------------------------------------------------------------
# Render seguro: roda num Blender SEPARADO, em segundo plano e com prioridade
# baixa (o computador e este Blender continuam livres). Quadro a quadro, refaz
# quadros pretos, continua de onde parou se for cancelado, e monta o MP4 com som.
# ---------------------------------------------------------------------
import os
import sys
import subprocess
import tempfile

RENDER = {"proc": None, "pasta": None, "status": "", "video": None}


def _ultima_linha():
    try:
        with open(os.path.join(RENDER["pasta"], "progresso.txt"), encoding="utf-8") as fh:
            linhas = [l.strip() for l in fh if l.strip()]
        return linhas[-1] if linhas else ""
    except (OSError, TypeError):
        return ""


def _redesenhar():
    try:
        for w in bpy.context.window_manager.windows:
            for a in w.screen.areas:
                if a.type == 'VIEW_3D':
                    a.tag_redraw()
    except Exception:
        pass


def _vigia():
    proc = RENDER["proc"]
    if proc is None:
        return None
    ult = _ultima_linha()
    if ult.startswith("QUADRO"):
        _, i, n = ult.split()[:3]
        RENDER["status"] = "Rendering frame %s of %s" % (i, n)
    elif ult.startswith("REFAZ"):
        RENDER["status"] = "Re-rendering black frame " + ult.split()[1]
    elif ult.startswith("CONFERINDO"):
        RENDER["status"] = "Checking for corrupted frames..."
    elif ult.startswith("CORRIGIDO"):
        RENDER["status"] = "Fixed corrupted frame " + ult.split()[1]
    elif ult.startswith("MONTANDO"):
        RENDER["status"] = "Assembling the MP4 with sound..."
    if proc.poll() is not None:
        if ult.startswith("FIM"):
            _, ref, seg, video = ult.split(" ", 3)
            RENDER["status"] = "Done in %d min (%s bad frames re-rendered)" % (int(seg) // 60, ref)
            RENDER["video"] = video
        elif ult.startswith("ERRO"):
            RENDER["status"] = "Error: " + ult[5:]
        else:
            RENDER["status"] = "Render stopped. Start it again to resume where it stopped."
        RENDER["proc"] = None
        _redesenhar()
        return None
    _redesenhar()
    return 2.0


def render_rodando():
    return RENDER["proc"] is not None and RENDER["proc"].poll() is None


ESTILO_ARQ = {'NORMAL': 'lowpoly', 'PIXEL': 'pixel', 'NEON': 'neon'}
PADROES_SAIDA = ('', '//diorama_procedural_', '//diorama_')


def nome_saida_auto(sc, caminho_blend=None):
    """//<projeto>_<estilo>_  ->  ex.: neon.blend em Neon = //neon_  ;  ultima.blend em Pixel = //ultima_pixel_"""
    caminho_blend = caminho_blend if caminho_blend is not None else bpy.data.filepath
    proj = bpy.path.clean_name(Path(caminho_blend).stem) if caminho_blend else 'diorama'
    est = ESTILO_ARQ.get(sc.diorama_settings.style, 'diorama')
    return '//%s_' % proj if proj.lower() == est else '//%s_%s_' % (proj, est)


def ajusta_saida(sc, caminho_blend=None):
    """Dá ao vídeo o nome do projeto + estilo, para um render não apagar o de outro projeto.
    Só mexe se o caminho ainda for o padrão (ou um nome automático nosso): se você
    escreveu um caminho seu em Output Properties, ele é respeitado."""
    if sc.get('diorama_studio_version') is None:
        return
    atual = sc.render.filepath
    if atual in PADROES_SAIDA or atual == sc.get('diorama_saida_auto'):
        novo = nome_saida_auto(sc, caminho_blend)
        if atual != novo:
            sc.render.filepath = novo
        sc['diorama_saida_auto'] = novo


@persistent
def _ao_salvar(*args):
    caminho = next((a for a in args if isinstance(a, str)), None)
    if not caminho or os.path.basename(caminho) == 'cena_render.blend':   # cópia do render seguro
        return
    for sc in bpy.data.scenes:
        ajusta_saida(sc, caminho)


@persistent
def _ao_abrir(*args):
    for sc in bpy.data.scenes:
        ajusta_saida(sc)


class DIORAMA_OT_render_direct(bpy.types.Operator):
    bl_idname = 'diorama.render_direct'
    bl_label = 'Render video (direct)'
    bl_description = 'Renders the video right here (Ctrl+F12), named after the project and the style'

    @classmethod
    def poll(cls, context):
        return context.scene.get('diorama_studio_version') is not None

    def execute(self, context):
        ajusta_saida(context.scene)
        bpy.ops.render.render('INVOKE_DEFAULT', animation=True)
        return {'FINISHED'}


class DIORAMA_OT_render_safe(bpy.types.Operator):
    bl_idname = 'diorama.render_safe'
    bl_label = 'Render video (safe)'
    bl_description = ('Renders in a separate Blender, in the background at low priority: '
                      'frame by frame, re-renders black or corrupted frames and assembles the MP4 with sound. '
                      'If you cancel, it resumes where it stopped next time')

    @classmethod
    def poll(cls, context):
        return context.scene.get('diorama_studio_version') is not None and not render_rodando()

    def execute(self, context):
        sc = context.scene
        ajusta_saida(sc)
        base = sc.render.filepath or '//diorama_'
        if base.startswith('//') and not bpy.data.filepath:
            base = os.path.join(tempfile.gettempdir(), base[2:])
        base = bpy.path.abspath(base)
        pasta = base.rstrip('_\\/ ') + '_quadros'
        os.makedirs(pasta, exist_ok=True)
        copia = os.path.join(pasta, 'cena_render.blend')
        try:
            bpy.ops.wm.save_as_mainfile(filepath=copia, copy=True, check_existing=False)
        except Exception as exc:
            self.report({'ERROR'}, 'Could not save the copy for rendering: %s' % exc)
            return {'CANCELLED'}
        worker = str(Path(__file__).with_name('render_worker.py'))
        cmd = [bpy.app.binary_path, '-b', copia, '-S', sc.name, '--python', worker, '--', pasta, base]
        kw = {}
        if sys.platform == 'win32':
            kw['creationflags'] = 0x00004000 | 0x08000000   # prioridade abaixo do normal, sem janela
        else:
            kw['preexec_fn'] = lambda: os.nice(10)
        open(os.path.join(pasta, 'progresso.txt'), 'w').close()
        saida = open(os.path.join(pasta, 'render_log.txt'), 'w', encoding='utf-8')
        RENDER.update(proc=subprocess.Popen(cmd, stdout=saida, stderr=subprocess.STDOUT, **kw),
                      pasta=pasta, status='Starting the background render...', video=None)
        bpy.app.timers.register(_vigia, first_interval=2.0)
        self.report({'INFO'}, 'Safe render started in the background. You can keep using Blender.')
        return {'FINISHED'}


class DIORAMA_OT_render_safe_cancel(bpy.types.Operator):
    bl_idname = 'diorama.render_safe_cancel'
    bl_label = 'Cancel render'
    bl_description = 'Stops the background render (finished frames are kept)'

    @classmethod
    def poll(cls, context):
        return render_rodando()

    def execute(self, context):
        RENDER["proc"].terminate()
        return {'FINISHED'}


class DIORAMA_OT_open_video(bpy.types.Operator):
    bl_idname = 'diorama.open_video'
    bl_label = 'Open video'
    bl_description = 'Opens the video the safe render finished'

    @classmethod
    def poll(cls, context):
        return bool(RENDER["video"]) and os.path.exists(RENDER["video"])

    def execute(self, context):
        bpy.ops.wm.path_open(filepath=RENDER["video"])
        return {'FINISHED'}


class DIORAMA_OT_check(bpy.types.Operator):
    bl_idname = 'diorama.check_collision'
    bl_label = 'Check collision'
    bl_description = 'Checks whether any jet touches the terrain (takes 1 to 3 minutes)'
    @classmethod
    def poll(cls, context):
        return context.scene.get('diorama_studio_version') is not None
    def execute(self, context):
        wm = context.window_manager
        wm.progress_begin(0, 100)
        try:
            folga, q, batidas = checar_colisao_cena(context.scene, 2, lambda t: wm.progress_update(int(t * 100)))
        except Exception as exc:
            self.report({'ERROR'}, str(exc))
            return {'CANCELLED'}
        finally:
            wm.progress_end()
        context.scene['diorama_colisao'] = ('HITS on %d frames (e.g. %s)' % (len(batidas), batidas[:5])
                                            if batidas else 'OK, smallest clearance %.3f (frame %s)' % (folga, q))
        self.report({'WARNING'} if batidas or folga < 0.05 else {'INFO'}, 'Collision: ' + context.scene['diorama_colisao'])
        return {'FINISHED'}


class DIORAMA_OT_generate(bpy.types.Operator):
    bl_idname = 'diorama.generate'
    bl_label = 'Generate new scene'
    bl_description = 'Creates an independent scene without deleting the original one'
    @classmethod
    def poll(cls, context):
        return context.window is not None and context.mode == 'OBJECT'
    def execute(self, context):
        old = context.scene
        p = old.diorama_settings
        keys = ('duration','speed','height','quality','seed','combat','weather','daynight','audio','cinematic','style')
        config = {k:getattr(p,k) for k in keys}
        biomes = ('deserto','floresta','neve','vulcao')
        config['biomes'] = [k for k in biomes if getattr(p,k)]
        if not config['biomes']:
            self.report({'ERROR'}, 'Select at least one biome.')
            return {'CANCELLED'}
        limpar_sons_antigos()
        config['audio_filename'] = 'diorama_som_' + uuid.uuid4().hex[:12] + '.wav'
        warnings = []
        prefs = context.preferences.edit
        interp = prefs.keyframe_new_interpolation_type
        rng = random.getstate()
        window = context.window
        scene = bpy.data.scenes.new('Diorama Studio V8.2')
        try:
            window.scene = scene
            for k in keys + biomes:
                setattr(scene.diorama_settings,k,getattr(p,k))
            path = Path(__file__).with_name('engine.py')
            env = {'__name__':'diorama_engine_run','__file__':str(path),'CONFIG':config,'WARNINGS':warnings}
            exec(compile(path.read_text(encoding='utf-8'),str(path),'exec'),env)
            scene['diorama_studio_version'] = '7.7.0'
            scene['diorama_combates'] = [list(c) for c in env.get('COMBATES', [])]
            scene['diorama_warnings'] = '\n'.join(warnings)
            ajusta_saida(scene)
            if warnings:
                self.report({'WARNING'}, 'Scene created with warnings: ' + '; '.join(warnings)[:350])
            else:
                self.report({'INFO'}, 'Diorama created: %d frames' % scene.frame_end)
            return {'FINISHED'}
        except Exception as exc:
            traceback.print_exc()
            window.scene = old
            scene.name = 'Diorama - incomplete generation'
            self.report({'ERROR'}, 'Generation failed: ' + str(exc)[:350] + ' (see the console)')
            return {'CANCELLED'}
        finally:
            prefs.keyframe_new_interpolation_type = interp
            random.setstate(rng)

class DIORAMA_PT_main(bpy.types.Panel):
    bl_label = 'Diorama Studio V8.2'
    bl_idname = 'DIORAMA_PT_main'
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Diorama'
    def draw(self, context):
        l = self.layout
        p = context.scene.diorama_settings
        b = l.box(); b.label(text='World and animation', icon='WORLD')
        for k in ('duration','speed','height','seed','quality','style'): b.prop(p,k)
        b.label(text=f'{p.duration * 30} frames | 30 FPS')
        b = l.box(); b.label(text='Biomes')
        for k in ('deserto','floresta','neve','vulcao'): b.prop(p,k)
        b = l.box(); b.label(text='Effects')
        for k in ('combat','weather','daynight','audio','cinematic'): b.prop(p,k)
        l.label(text='Changes require a new generation.')
        l.operator('diorama.generate', icon='ADD')
        if context.scene.get('diorama_studio_version'):
            r = l.row(); r.operator('screen.animation_play', text='Play / pause', icon='PLAY')
            l.operator('render.render', text='Render frame', icon='RENDER_STILL').animation = False
            if render_rodando():
                bx = l.box(); bx.label(text=RENDER['status'] or 'Rendering...', icon='TIME')
                bx.operator('diorama.render_safe_cancel', icon='CANCEL')
            else:
                l.operator('diorama.render_safe', icon='RENDER_ANIMATION')
                if RENDER['status']:
                    l.label(text=RENDER['status'], icon='INFO')
                if RENDER['video']:
                    l.operator('diorama.open_video', icon='FILE_MOVIE')
            l.operator('diorama.render_direct', icon='RENDER_ANIMATION')
            l.label(text='Video: ' + bpy.path.basename(context.scene.render.filepath.rstrip('_') or 'diorama') + '_0001-....mp4', icon='FILE_MOVIE')
            l.operator('diorama.check_collision', icon='MOD_PHYSICS')
            if context.scene.get('diorama_colisao'):
                bate = context.scene['diorama_colisao'].startswith('HITS')
                l.label(text=context.scene['diorama_colisao'], icon='ERROR' if bate else 'CHECKMARK')
            if context.scene.get('diorama_warnings'): l.label(text='Generated with warnings (console)', icon='ERROR')

classes = (DioramaSettings, DIORAMA_OT_render_direct, DIORAMA_OT_render_safe, DIORAMA_OT_render_safe_cancel, DIORAMA_OT_open_video, DIORAMA_OT_check, DIORAMA_OT_generate, DIORAMA_PT_main)
def register():
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Scene.diorama_settings = PointerProperty(type=DioramaSettings)
    if _ao_salvar not in bpy.app.handlers.save_pre:
        bpy.app.handlers.save_pre.append(_ao_salvar)
    if _ao_abrir not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_ao_abrir)
def unregister():
    for lista, f in ((bpy.app.handlers.save_pre, _ao_salvar), (bpy.app.handlers.load_post, _ao_abrir)):
        if f in lista:
            lista.remove(f)
    del bpy.types.Scene.diorama_settings
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
if __name__ == '__main__': register()
