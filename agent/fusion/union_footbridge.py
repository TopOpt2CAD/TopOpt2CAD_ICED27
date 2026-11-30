import adsk.core, adsk.fusion

TARGET = 'design_0'
TOOLS = ['design_1', 'design_2', 'ND_deck']
NAME = 'footbridge_cad'


def run(_context: str):
    app = adsk.core.Application.get()
    design = adsk.fusion.Design.cast(app.activeProduct)
    root = design.rootComponent
    tgt = root.bRepBodies.itemByName(TARGET)
    tools = adsk.core.ObjectCollection.create()
    for n in TOOLS:
        tools.add(root.bRepBodies.itemByName(n))
    ci = root.features.combineFeatures.createInput(tgt, tools)
    ci.operation = adsk.fusion.FeatureOperations.JoinFeatureOperation
    ci.isKeepToolBodies = False
    cf = root.features.combineFeatures.add(ci)
    cf.name = 'B5_join'
    print('B5 bodies after join', root.bRepBodies.count)
    st = {}
    for i in range(root.bRepBodies.count):
        b = root.bRepBodies.item(i)
        if i == 0:
            b.name = NAME
        for j in range(b.faces.count):
            t = b.faces.item(j).geometry.surfaceType
            st[t] = st.get(t, 0) + 1
        bb = b.boundingBox
        print('  ', b.name, 'solid', b.isSolid, 'lumps', b.lumps.count, 'shells', b.shells.count, 'faces', b.faces.count,
              'vol mm3', round(b.volume * 1000, 1),
              'bbox mm', [round(10 * x, 2) for x in (bb.minPoint.x, bb.minPoint.y, bb.minPoint.z, bb.maxPoint.x, bb.maxPoint.y, bb.maxPoint.z)])
    print('  surface types', st)
    tl = design.timeline
    print('  timeline', [(tl.item(i).entity.name if tl.item(i).entity else '?', tl.item(i).healthState) for i in range(tl.count)])
