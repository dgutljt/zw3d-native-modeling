#include "zwapi_sketch_constraint.h"
#include "zwapi_sketch_dimension.h"
#include "zwapi_linkmanager.h"
#include "zwapi_face.h"
#include "zwapi_math_point.h"
#include "zwapi_brep_shape.h"
#include "zwapi_cmd_shape.h"
#include "section_drive.inc"
struct CutPoint {double x,y,m,n;int arc;};
struct Step {int kind; int cut; double a[8]; int first,count; const char* variable;};
