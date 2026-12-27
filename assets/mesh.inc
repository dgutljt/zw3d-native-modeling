static int exportMesh(const char *fn){
    vxLongPath p={}; int size=snprintf(p,sizeof p,"%s\\mesh\\%s",work,fn);
    if(size<0 || size+10>=(int)sizeof p)return 1;
    char *suffix=strrchr(p,'.'); if(!suffix)return 1;
    strcpy(suffix,".stl");
    if(GetFileAttributesA(p)!=INVALID_FILE_ATTRIBUTES)return 1;
    svxSTLData d={}; CHECK(cvxFileExportInit(VX_EXPORT_TYPE_STL,0,&d));
    d.FileFormat=0;d.Translate=0;d.Coordinate=0;d.TessellationTol=0.018;
    CHECK(cvxFileExport(VX_EXPORT_TYPE_STL,p,&d));
    LOG("mesh\t%s\n",fn);return 0;
}
