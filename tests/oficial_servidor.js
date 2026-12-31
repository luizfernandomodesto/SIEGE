// O Node que fica aberto durante os testes (veja node_unico.py): uma linha de JSON entra e uma sai, com "=" na
// frente (a resposta) ou "!" (o texto do erro).
//
// Cada pedido roda o oficial_falso.js inteiro, do começo, num contexto novo do vm: variáveis, classes e até o Array e o Date são
// só daquele pedido, como quando o Node abria e fechava a cada um. O que fica entre um pedido e outro é só o texto já compilado.
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const arquivo = path.join(__dirname, 'oficial_falso.js');
const falso = new vm.Script(`(function (require, process) {${fs.readFileSync(arquivo, 'utf8')}\n})`, { filename: arquivo });

const comoErro = (erro) => '!' + JSON.stringify(String((erro && erro.stack) || erro));

function atender(entrada) {
  let saida = null;
  const escrever = (texto) => { if (saida === null) saida = String(texto); };      // (vale a primeira: depois de "sair", nada muda)
  const modulos = {
    vm,
    fs: { readFileSync: () => entrada, writeFileSync: (_, texto) => escrever(texto) },
  };
  const processo = {
    stdout: { write: escrever },
    exit: () => { throw new Error('o Google cortou o script'); },      // (a resposta já foi escrita: o que vier depois não conta)
  };
  try {
    // (sem o Object.prototype daqui: por ele, o script chegaria aos nativos deste Node, que fica aberto)
    falso.runInContext(vm.createContext(Object.create(null)))((nome) => modulos[nome], processo);
  } catch (erro) {
    if (saida === null) return comoErro(erro);
  }
  return '=' + saida;
}

// A promessa que ninguém tratou é erro do pedido que a fez, não do seguinte. Esta variável é uma só para todos os pedidos: só dá
// certo porque chega um pedido por vez (o node_unico.py espera a resposta, com o cadeado, antes de mandar o próximo).
let rejeitada = null;
process.on('unhandledRejection', (erro) => { rejeitada = comoErro(erro); });

let chegando = [];
process.stdin.on('data', (pedaco) => {
  let resto = pedaco;
  for (let fim = resto.indexOf(10); fim >= 0; fim = resto.indexOf(10)) {
    const linha = Buffer.concat([...chegando, resto.subarray(0, fim)]).toString('utf8');
    chegando = [];
    resto = resto.subarray(fim + 1);
    const resposta = atender(linha);
    setImmediate(() => {
      process.stdout.write((rejeitada || resposta) + '\n');
      rejeitada = null;
    });
  }
  if (resto.length) chegando.push(resto);
});
// Quando quem abriu fecha a entrada (ou morre), não sobra nada para esperar e o Node termina sozinho.
