:- encoding(utf8).
:- use_module(library(plunit)).
:- consult(medicina).

:- begin_tests(diagnostico).

test(gripe_con_fiebre_y_dolor_de_cuerpo) :-
    p_diagnosticar(["fiebre", "dolor_de_cuerpo"], 30, no, R),
    [D|_] = R.diagnosticos,
    D.enfermedad == gripe,
    R.referir == no.

test(gripe_con_cuatro_criterios_es_alta) :-
    p_diagnosticar([fiebre, dolor_muscular, congestion, tos], 30, no, R),
    [D|_] = R.diagnosticos,
    D.probabilidad == alta.

test(alergia_se_descarta_con_fiebre) :-
    p_diagnosticar([estornudos, picazon_de_ojos, fiebre], 30, no, R),
    \+ ( member(D, R.diagnosticos), D.enfermedad == alergia_estacional ),
    member(X, R.descartadas),
    X.enfermedad == alergia_estacional.

test(faringitis_se_descarta_con_tos) :-
    p_diagnosticar([dolor_de_garganta, fiebre, tos], 30, no, R),
    \+ ( member(D, R.diagnosticos), D.enfermedad == faringitis_bacteriana ).

test(alarma_de_emergencia_refiere) :-
    p_diagnosticar([fiebre, dolor_de_pecho], 40, no, R),
    R.referir == emergencias.

test(alarma_de_medico_refiere) :-
    p_diagnosticar([evacuaciones_liquidas, sangre_en_heces], 40, no, R),
    R.referir == medico.

test(fiebre_en_embarazo_refiere) :-
    p_diagnosticar([fiebre, dolor_muscular], 28, si, R),
    R.referir == medico.

test(sin_diagnostico_refiere_al_medico) :-
    p_diagnosticar([picazon_en_el_pie], 30, no, R),
    R.diagnosticos == [],
    R.referir == medico,
    R.no_reconocidos == [picazon_en_el_pie].

test(diabetes_siempre_se_refiere) :-
    p_diagnosticar([sed, orina_frecuente], 50, no, R),
    R.referir == medico.

:- end_tests(diagnostico).

:- begin_tests(recomendacion).

seguros(R, Ids) :- findall(M, (member(D, R.seguros), M = D.medicamento), Ids).
descartados(R, Ids) :- findall(M, (member(D, R.descartados), M = D.medicamento), Ids).

test(embarazo_descarta_antiinflamatorios) :-
    p_recomendar(gripe, [tos], 30, si, [], [], R),
    descartados(R, Desc),
    memberchk(ibuprofeno, Desc),
    memberchk(acido_acetilsalicilico, Desc),
    seguros(R, Seg),
    memberchk(paracetamol, Seg).

test(alergia_a_aine_descarta_ibuprofeno) :-
    p_recomendar(dolor_de_cabeza, [dolor_de_cabeza], 30, no, [aines], [], R),
    seguros(R, Seg),
    \+ memberchk(ibuprofeno, Seg),
    \+ memberchk(acido_acetilsalicilico, Seg),
    memberchk(paracetamol, Seg).

test(alergia_a_penicilina_descarta_amoxicilina) :-
    p_recomendar(faringitis, [dolor_de_garganta], 30, no, [penicilina], [], R),
    seguros(R, Seg),
    \+ memberchk(amoxicilina, Seg).

test(interaccion_grave_descarta) :-
    p_recomendar(gripe, [fiebre], 40, no, [], [warfarina], R),
    descartados(R, Desc),
    memberchk(ibuprofeno, Desc).

test(interaccion_moderada_solo_avisa) :-
    p_recomendar(gripe, [fiebre], 40, no, [], [warfarina], R),
    member(D, R.seguros),
    D.medicamento == paracetamol, !,
    D.advertencias \== [].

test(menor_no_recibe_aspirina) :-
    p_recomendar(gripe, [fiebre], 10, no, [], [], R),
    descartados(R, Desc),
    memberchk(acido_acetilsalicilico, Desc).

test(menor_no_recibe_dosis_de_adulto) :-
    p_recomendar(gripe, [fiebre], 10, no, [], [], R),
    member(D, R.seguros),
    D.medicamento == paracetamol, !,
    sub_string(D.dosis, 0, _, _, "Sin dosis").

test(alarma_no_recomienda) :-
    p_recomendar(gripe, [fiebre, dificultad_para_respirar], 30, no, [], [], R),
    R.recomienda == false,
    R.referir == emergencias,
    R.seguros == [].

test(sin_seguros_refiere) :-
    p_recomendar(faringitis, [dolor_de_garganta], 30, no, [acetaminofen, ibuprofeno, penicilina, macrolidos], [], R),
    R.recomienda == false,
    R.referir == medico.

test(enfermedad_desconocida) :-
    p_recomendar(fiebre_inventada, [], 30, no, [], [], R),
    R.encontrado == false.

test(sin_dosis_si_no_esta_en_el_catalogo) :-
    p_recomendar(gripe, [fiebre], 30, no, [], [], R),
    member(D, R.seguros),
    D.medicamento == fenilefrina,
    sub_string(D.dosis, 0, _, _, "Sin dosis").

:- end_tests(recomendacion).

:- begin_tests(interacciones).

test(par_grave) :-
    p_interacciones([ibuprofeno, aspirina], R),
    [P] = R.pares,
    P.gravedad == grave.

test(sin_interaccion) :-
    p_interacciones([paracetamol, loratadina], R),
    R.pares == [].

test(medicamento_desconocido) :-
    p_interacciones([paracetamol, xyz], R),
    R.sin_datos == [xyz].

:- end_tests(interacciones).

:- begin_tests(alternativas).

test(alternativas_seguras_en_embarazo) :-
    p_alternativas(ibuprofeno, 30, si, [], [], R),
    findall(M, (member(D, R.alternativas), M = D.medicamento), Ms),
    memberchk(paracetamol, Ms),
    \+ memberchk(acido_acetilsalicilico, Ms).

test(medicamento_desconocido) :-
    p_alternativas(xyz, 30, no, [], [], R),
    R.conocido == false.

:- end_tests(alternativas).

:- begin_tests(farmacia).

test(dengue_se_refiere) :-
    p_diagnosticar([fiebre, dolor_de_cabeza, dolor_retroocular], 30, no, R),
    member(D, R.diagnosticos), D.enfermedad == dengue, !,
    R.referir == medico.

test(dengue_posible_descarta_antiinflamatorios) :-
    p_recomendar(gripe, [fiebre, dolor_muscular, dolor_retroocular], 30, no, [], [], R),
    findall(M, (member(D, R.descartados), M = D.medicamento), Ms),
    memberchk(ibuprofeno, Ms).

test(loperamida_no_con_fiebre) :-
    p_recomendar(diarrea, [diarrea, fiebre], 30, no, [], [], R),
    findall(M, (member(D, R.seguros), M = D.medicamento), Ms),
    \+ memberchk(loperamida, Ms).

test(alergia_a_macrolidos_descarta_azitromicina) :-
    p_recomendar(faringitis, [dolor_de_garganta], 30, no, [macrolidos], [], R),
    findall(M, (member(D, R.seguros), M = D.medicamento), Ms),
    \+ memberchk(azitromicina, Ms).

test(rinitis_es_alergia_estacional) :-
    p_recomendar(rinitis_alergica, [estornudos], 30, no, [], [], R),
    R.encontrado == true.

:- end_tests(farmacia).
