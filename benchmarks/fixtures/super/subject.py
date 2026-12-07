class Base:
    def label(self): return 'A'
class Label(Base):
    def label(self): return super(Label, self).label() + 'B'
def run(x):
    return Label().label() * x
