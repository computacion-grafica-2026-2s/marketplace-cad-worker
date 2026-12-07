cmake_minimum_required(VERSION 3.27)
project(pdf3d_native CXX)

set(CMAKE_CXX_STANDARD 17)
set(ASY_PRC_DIR "${CMAKE_CURRENT_LIST_DIR}/src/asymptote/prc" CACHE PATH "Asymptote prc/ directory")

add_subdirectory(${ASY_PRC_DIR} prc)
add_executable(mesh2prc mesh2prc.cc)
target_link_libraries(mesh2prc PRIVATE PRC)
# describePRC: Asymptote's independent PRC *reader* (dumps the product tree, materials and
# tessellations). Used only to verify our PRC output.
set(PRCTOOLS ${ASY_PRC_DIR}/PRCTools)
add_executable(describePRC
  ${PRCTOOLS}/bitData.cc ${PRCTOOLS}/inflation.cc ${ASY_PRC_DIR}/PRCdouble.cc
  ${PRCTOOLS}/iPRCFile.cc ${PRCTOOLS}/describePRC.cc ${PRCTOOLS}/describeMain.cc)
target_include_directories(describePRC PRIVATE ${PRCTOOLS} ${ASY_PRC_DIR}/include ${ASY_PRC_DIR}/include/prc)
find_package(ZLIB REQUIRED)
target_link_libraries(describePRC PRIVATE ZLIB::ZLIB)

install(TARGETS mesh2prc describePRC RUNTIME DESTINATION bin)
