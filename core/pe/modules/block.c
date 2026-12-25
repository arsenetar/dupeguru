/* Created By: Virgil Dupras
 * Created On: 2010-01-30
 * Copyright 2014 Hardcoded Software (http://www.hardcoded.net)
 *
 * This software is licensed under the "BSD" License as described in the
 * "LICENSE" file, which should be included with this package. The terms are
 * also available at http://www.hardcoded.net/licenses/bsd_license
 */

#include "common.h"
#include <math.h>
#include <string.h>
#include <time.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#endif

/* avgdiff/maxdiff has been called with empty lists */
static PyObject *NoBlocksError;
/* avgdiff/maxdiff has been called with 2 block lists of different size. */
static PyObject *DifferentBlockCountError;

/* Returns a 3 sized tuple containing the mean color of 'image'.
 * image: a PIL image or crop.
 */
static PyObject *getblock(PyObject *image) {
  int i, totr, totg, totb;
  Py_ssize_t pixel_count;
  PyObject *ppixels;

  totr = totg = totb = 0;
  ppixels = PyObject_CallMethod(image, "getdata", NULL);
  if (ppixels == NULL) {
    return NULL;
  }

  pixel_count = PySequence_Length(ppixels);
  for (i = 0; i < pixel_count; i++) {
    PyObject *ppixel, *pr, *pg, *pb;
    int r, g, b;

    ppixel = PySequence_ITEM(ppixels, i);
    pr = PySequence_ITEM(ppixel, 0);
    pg = PySequence_ITEM(ppixel, 1);
    pb = PySequence_ITEM(ppixel, 2);
    Py_DECREF(ppixel);
    r = PyLong_AsLong(pr);
    g = PyLong_AsLong(pg);
    b = PyLong_AsLong(pb);
    Py_DECREF(pr);
    Py_DECREF(pg);
    Py_DECREF(pb);

    totr += r;
    totg += g;
    totb += b;
  }

  Py_DECREF(ppixels);

  if (pixel_count) {
    totr /= pixel_count;
    totg /= pixel_count;
    totb /= pixel_count;
  }

  return inttuple(3, totr, totg, totb);
}

/* Returns the difference between the first block and the second.
 * It returns an absolute sum of the 3 differences (RGB).
 */
static int diff(PyObject *first, PyObject *second) {
  int r1, g1, b1, r2, b2, g2;
  PyObject *pr, *pg, *pb;
  pr = PySequence_ITEM(first, 0);
  pg = PySequence_ITEM(first, 1);
  pb = PySequence_ITEM(first, 2);
  r1 = PyLong_AsLong(pr);
  g1 = PyLong_AsLong(pg);
  b1 = PyLong_AsLong(pb);
  Py_DECREF(pr);
  Py_DECREF(pg);
  Py_DECREF(pb);

  pr = PySequence_ITEM(second, 0);
  pg = PySequence_ITEM(second, 1);
  pb = PySequence_ITEM(second, 2);
  r2 = PyLong_AsLong(pr);
  g2 = PyLong_AsLong(pg);
  b2 = PyLong_AsLong(pb);
  Py_DECREF(pr);
  Py_DECREF(pg);
  Py_DECREF(pb);

  return abs(r1 - r2) + abs(g1 - g2) + abs(b1 - b2);
}

PyDoc_STRVAR(block_getblocks2_doc,
             "Returns a list of blocks (3 sized tuples).\n\
\n\
image: A PIL image to base the blocks on.\n\
block_count_per_side: This integer determine the number of blocks the function will return.\n\
If it is 10, for example, 100 blocks will be returns (10 width, 10 height). The blocks will not\n\
necessarely cover square areas. The area covered by each block will be proportional to the image\n\
itself.\n");

static PyObject *block_getblocks2(PyObject *self, PyObject *args) {
  int block_count_per_side, width, height, block_width, block_height, ih;
  PyObject *image;
  PyObject *pimage_size, *pwidth, *pheight;
  PyObject *result;

  if (!PyArg_ParseTuple(args, "Oi", &image, &block_count_per_side)) {
    return NULL;
  }

  pimage_size = PyObject_GetAttrString(image, "size");
  pwidth = PySequence_ITEM(pimage_size, 0);
  pheight = PySequence_ITEM(pimage_size, 1);
  width = PyLong_AsLong(pwidth);
  height = PyLong_AsLong(pheight);
  Py_DECREF(pimage_size);
  Py_DECREF(pwidth);
  Py_DECREF(pheight);

  if (!(width && height)) {
    return PyList_New(0);
  }

  block_width = max(width / block_count_per_side, 1);
  block_height = max(height / block_count_per_side, 1);

  result = PyList_New((Py_ssize_t)block_count_per_side * block_count_per_side);
  if (result == NULL) {
    return NULL;
  }

  for (ih = 0; ih < block_count_per_side; ih++) {
    int top, bottom, iw;
    top = min(ih * block_height, height - block_height);
    bottom = top + block_height;
    for (iw = 0; iw < block_count_per_side; iw++) {
      int left, right;
      PyObject *pbox;
      PyObject *pmethodname;
      PyObject *pcrop;
      PyObject *pblock;

      left = min(iw * block_width, width - block_width);
      right = left + block_width;
      pbox = inttuple(4, left, top, right, bottom);
      pmethodname = PyUnicode_FromString("crop");
      pcrop = PyObject_CallMethodObjArgs(image, pmethodname, pbox, NULL);
      Py_DECREF(pmethodname);
      Py_DECREF(pbox);
      if (pcrop == NULL) {
        Py_DECREF(result);
        return NULL;
      }
      pblock = getblock(pcrop);
      Py_DECREF(pcrop);
      if (pblock == NULL) {
        Py_DECREF(result);
        return NULL;
      }
      PyList_SET_ITEM(result, ih * block_count_per_side + iw, pblock);
    }
  }

  return result;
}



static int block_unpack_color(PyObject *block, long *r, long *g, long *b) {
  PyObject *pr, *pg, *pb;
  if (PyTuple_Check(block) && PyTuple_GET_SIZE(block) == 3) {
    pr = PyTuple_GET_ITEM(block, 0);
    pg = PyTuple_GET_ITEM(block, 1);
    pb = PyTuple_GET_ITEM(block, 2);
    Py_INCREF(pr);
    Py_INCREF(pg);
    Py_INCREF(pb);
  } else {
    PyObject *seq = PySequence_Fast(block, "block must be a sequence");
    if (seq == NULL) {
      return -1;
    }
    if (PySequence_Fast_GET_SIZE(seq) != 3) {
      Py_DECREF(seq);
      PyErr_SetString(PyExc_ValueError, "block must contain exactly 3 values");
      return -1;
    }
    pr = PySequence_Fast_GET_ITEM(seq, 0);
    pg = PySequence_Fast_GET_ITEM(seq, 1);
    pb = PySequence_Fast_GET_ITEM(seq, 2);
    Py_INCREF(pr);
    Py_INCREF(pg);
    Py_INCREF(pb);
    Py_DECREF(seq);
  }
  *r = PyLong_AsLong(pr);
  *g = PyLong_AsLong(pg);
  *b = PyLong_AsLong(pb);
  Py_DECREF(pr);
  Py_DECREF(pg);
  Py_DECREF(pb);
  if ((*r == -1 || *g == -1 || *b == -1) && PyErr_Occurred()) {
    return -1;
  }
  return 0;
}

PyDoc_STRVAR(block_similarity_doc,
             "Returns a similarity score from 0 to 100 between two block lists.\n\
\n\
The score combines the mean RGB difference (a colour similarity) with the\n\
Pearson correlation of the block luminance grids (a structure similarity).\n\
Using the block grid as a perceptual descriptor makes the score robust to\n\
compression/resizing while rejecting images whose colours are similar but\n\
whose layout differs.\n");

static PyObject *block_similarity(PyObject *self, PyObject *args) {
  PyObject *first, *second;
  Py_ssize_t count, i;
  double color_diff = 0.0, sum1 = 0.0, sum2 = 0.0;
  double mean1, mean2, cov = 0.0, var1 = 0.0, var2 = 0.0;
  double lum1_item, lum2_item, color_sim, corr_sim, score;
  double weighted_diff = 0.0, weighted_sq_diff = 0.0, weight_sum = 0.0;
  double *lum1 = NULL, *lum2 = NULL, *diffs = NULL;
  long result;

  if (!PyArg_ParseTuple(args, "OO", &first, &second)) {
    return NULL;
  }
  count = PySequence_Length(first);
  if (count != PySequence_Length(second)) {
    PyErr_SetString(DifferentBlockCountError, "");
    return NULL;
  }
  if (!count) {
    PyErr_SetString(NoBlocksError, "");
    return NULL;
  }
  lum1 = (double *)PyMem_Malloc(sizeof(double) * (size_t)count);
  lum2 = (double *)PyMem_Malloc(sizeof(double) * (size_t)count);
  diffs = (double *)PyMem_Malloc(sizeof(double) * (size_t)count);
  if (lum1 == NULL || lum2 == NULL || diffs == NULL) {
    PyMem_Free(lum1);
    PyMem_Free(lum2);
    PyMem_Free(diffs);
    return PyErr_NoMemory();
  }

  for (i = 0; i < count; i++) {
    PyObject *item1 = PySequence_ITEM(first, i);
    PyObject *item2 = PySequence_ITEM(second, i);
    long r1, g1, b1, r2, g2, b2;
    if (item1 == NULL || item2 == NULL) {
      Py_XDECREF(item1);
      Py_XDECREF(item2);
      PyMem_Free(lum1);
      PyMem_Free(lum2);
      PyMem_Free(diffs);
      return NULL;
    }
    if (block_unpack_color(item1, &r1, &g1, &b1) < 0 ||
        block_unpack_color(item2, &r2, &g2, &b2) < 0) {
      Py_DECREF(item1);
      Py_DECREF(item2);
      PyMem_Free(lum1);
      PyMem_Free(lum2);
      PyMem_Free(diffs);
      return NULL;
    }
    Py_DECREF(item1);
    Py_DECREF(item2);
    diffs[i] = (double)(labs(r1 - r2) + labs(g1 - g2) + labs(b1 - b2));
    color_diff += diffs[i];
    lum1[i] = (299.0 * (double)r1 + 587.0 * (double)g1 + 114.0 * (double)b1) / 1000.0;
    lum2[i] = (299.0 * (double)r2 + 587.0 * (double)g2 + 114.0 * (double)b2) / 1000.0;
    sum1 += lum1[i];
    sum2 += lum2[i];
  }

  mean1 = sum1 / (double)count;
  mean2 = sum2 / (double)count;
  for (i = 0; i < count; i++) {
    double salience1, salience2, salience, weight;
    lum1_item = lum1[i] - mean1;
    lum2_item = lum2[i] - mean2;
    cov += lum1_item * lum2_item;
    var1 += lum1_item * lum1_item;
    var2 += lum2_item * lum2_item;

    /* Give blocks that stand out from the image's overall luminance more
     * weight. This keeps large uniform backgrounds (e.g. solid-colour
     * wallpapers) from dominating the colour score when a small foreground
     * differs between two images. */
    salience1 = fabs(lum1_item) / 255.0;
    salience2 = fabs(lum2_item) / 255.0;
    salience = salience1 > salience2 ? salience1 : salience2;
    weight = 0.001 + salience * salience;
    weighted_diff += diffs[i] * weight;
    weighted_sq_diff += diffs[i] * diffs[i] * weight;
    weight_sum += weight;
  }
  PyMem_Free(lum1);
  PyMem_Free(lum2);
  PyMem_Free(diffs);

  if (weight_sum > 0.0) {
    double weighted_mean = weighted_diff / weight_sum;
    double weighted_rms = sqrt(weighted_sq_diff / weight_sum);
    /* Mean difference catches overall colour/exposure shifts; RMS also
     * penalizes localized structural colour changes that a 15x15 average
     * alone would smooth away (e.g. different landscape scenes that all
     * share a bright-sky/darker-ground layout). */
    color_sim = 1.0 - (weighted_mean + 3.0 * weighted_rms) / (3.0 * 255.0);
  } else {
    color_sim = 1.0;
  }
  if (color_sim < 0.0) {
    color_sim = 0.0;
  } else if (color_sim > 1.0) {
    color_sim = 1.0;
  }
  if (var1 <= 1e-6 && var2 <= 1e-6) {
    /* Two flat images: structure carries no information, so only identical
     * colours count as a match. */
    corr_sim = color_diff <= 1e-9 ? 1.0 : 0.0;
  } else if (var1 <= 1e-6 || var2 <= 1e-6) {
    corr_sim = 0.0;
  } else {
    corr_sim = cov / sqrt(var1 * var2);
    if (corr_sim < 0.0) {
      corr_sim = 0.0;
    } else if (corr_sim > 1.0) {
      corr_sim = 1.0;
    }
  }

  score = 0.55 * corr_sim + 0.45 * color_sim;
  result = (long)(score * 100.0 + 0.5);
  if (result < 0) {
    result = 0;
  } else if (result > 100) {
    result = 100;
  }
  return PyLong_FromLong(result);
}

PyDoc_STRVAR(block_compare_packed_doc,
             "Compare packed picture block groups.\n\
\n\
Each picture is a tuple ``(picture_id, is_ref, blocks)`` where ``blocks`` is a\n\
sequence of up to eight packed RGB byte strings (675 bytes for a 15x15 grid).\n\
The pair loop, mean-colour prefilter and similarity calculation all run in C,\n\
avoiding per-pair Python-object traversal. This is the matcher used by\n\
``core.pe.matchblock``.\n");

typedef struct {
  long id;
  int is_ref;
  const unsigned char *block_data[8];
  Py_ssize_t block_len[8];
  double mean[3];
  int has_mean;
  double *lum0;
  double lum_mean0;
  double lum_var0;
  Py_ssize_t block_count0;
} PackedPicture;

typedef struct {
  PackedPicture *pictures;
  double *lum_buffer;
  PyObject **owned;
  Py_ssize_t owned_count;
  Py_ssize_t count;
  Py_ssize_t max_block_count;
} PackedGroup;

static void free_packed_group(PackedGroup *group) {
  Py_ssize_t i;
  PyMem_Free(group->lum_buffer);
  if (group->pictures != NULL) {
    PyMem_Free(group->pictures);
  }
  if (group->owned != NULL) {
    for (i = 0; i < group->owned_count; i++) {
      Py_XDECREF(group->owned[i]);
    }
    PyMem_Free(group->owned);
  }
  memset(group, 0, sizeof(*group));
}

static int packed_group_reserve_owned(PackedGroup *group, Py_ssize_t capacity) {
  group->owned = (PyObject **)PyMem_Malloc(sizeof(PyObject *) * (size_t)capacity);
  if (group->owned == NULL) {
    PyErr_NoMemory();
    return -1;
  }
  group->owned_count = 0;
  return 0;
}

static int packed_group_own(PackedGroup *group, PyObject *obj) {
  group->owned[group->owned_count++] = obj;
  return 0;
}

static int build_packed_group(PyObject *seq_obj, int rotation_mode, PackedGroup *group) {
  PyObject *seq_fast;
  Py_ssize_t count, i;
  memset(group, 0, sizeof(*group));
  seq_fast = PySequence_Fast(seq_obj, "packed pictures must be a sequence");
  if (seq_fast == NULL) {
    return -1;
  }
  count = PySequence_Fast_GET_SIZE(seq_fast);
  group->count = count;
  if (packed_group_reserve_owned(group, count * 2 + 1) < 0) {
    Py_DECREF(seq_fast);
    free_packed_group(group);
    return -1;
  }
  packed_group_own(group, seq_fast);
  if (count == 0) {
    return 0;
  }
  group->pictures = (PackedPicture *)PyMem_Calloc((size_t)count, sizeof(PackedPicture));
  if (group->pictures == NULL) {
    PyErr_NoMemory();
    free_packed_group(group);
    return -1;
  }
  for (i = 0; i < count; i++) {
    PackedPicture *picture = &group->pictures[i];
    PyObject *item = PySequence_Fast_GET_ITEM(seq_fast, i);
    PyObject *item_fast = PySequence_Fast(item, "packed picture must be a tuple");
    PyObject *blocks_fast;
    Py_ssize_t slot_count, slot;
    if (item_fast == NULL) {
      free_packed_group(group);
      return -1;
    }
    packed_group_own(group, item_fast);
    if (PySequence_Fast_GET_SIZE(item_fast) < 3) {
      PyErr_SetString(PyExc_TypeError, "packed picture must be (id, is_ref, blocks)");
      free_packed_group(group);
      return -1;
    }
    picture->id = PyLong_AsLong(PySequence_Fast_GET_ITEM(item_fast, 0));
    if (picture->id == -1 && PyErr_Occurred()) {
      free_packed_group(group);
      return -1;
    }
    {
      long is_ref_value = PyLong_AsLong(PySequence_Fast_GET_ITEM(item_fast, 1));
      if (is_ref_value == -1 && PyErr_Occurred()) {
        free_packed_group(group);
        return -1;
      }
      picture->is_ref = is_ref_value != 0;
    }
    blocks_fast = PySequence_Fast(PySequence_Fast_GET_ITEM(item_fast, 2), "packed blocks must be a sequence");
    if (blocks_fast == NULL) {
      free_packed_group(group);
      return -1;
    }
    packed_group_own(group, blocks_fast);
    slot_count = PySequence_Fast_GET_SIZE(blocks_fast);
    if (slot_count > 8) {
      slot_count = 8;
    }
    for (slot = 0; slot < 8; slot++) {
      PyObject *block_obj;
      picture->block_data[slot] = NULL;
      picture->block_len[slot] = 0;
      if (slot >= slot_count) {
        continue;
      }
      block_obj = PySequence_Fast_GET_ITEM(blocks_fast, slot);
      if (block_obj == Py_None) {
        continue;
      }
      if (!PyBytes_Check(block_obj)) {
        PyErr_SetString(PyExc_TypeError, "packed blocks must be bytes");
        free_packed_group(group);
        return -1;
      }
      picture->block_data[slot] = (const unsigned char *)PyBytes_AS_STRING(block_obj);
      picture->block_len[slot] = PyBytes_GET_SIZE(block_obj);
      if (picture->block_len[slot] % 3 == 0) {
        Py_ssize_t blocks = picture->block_len[slot] / 3;
        if (blocks > group->max_block_count) {
          group->max_block_count = blocks;
        }
      }
    }
    if (picture->block_len[0] > 0 && picture->block_len[0] % 3 == 0) {
      picture->block_count0 = picture->block_len[0] / 3;
    }
  }
  {
    size_t total_lum = 0;
    size_t lum_offset = 0;
    for (i = 0; i < count; i++) {
      total_lum += (size_t)group->pictures[i].block_count0;
    }
    if (total_lum > 0) {
      group->lum_buffer = (double *)PyMem_Malloc(sizeof(double) * total_lum);
      if (group->lum_buffer == NULL) {
        PyErr_NoMemory();
        free_packed_group(group);
        return -1;
      }
    }
    for (i = 0; i < count; i++) {
      PackedPicture *picture = &group->pictures[i];
      Py_ssize_t block_count = picture->block_count0;
      Py_ssize_t j;
      double lum_sum = 0.0;
      if (block_count <= 0) {
        continue;
      }
      picture->lum0 = group->lum_buffer + lum_offset;
      lum_offset += (size_t)block_count;
      if (!rotation_mode) {
        double sums[3] = {0.0, 0.0, 0.0};
        for (j = 0; j < block_count; j++) {
          const unsigned char *pixel = picture->block_data[0] + j * 3;
          sums[0] += (double)pixel[0];
          sums[1] += (double)pixel[1];
          sums[2] += (double)pixel[2];
          picture->lum0[j] = (299.0 * pixel[0] + 587.0 * pixel[1] + 114.0 * pixel[2]) / 1000.0;
          lum_sum += picture->lum0[j];
        }
        picture->mean[0] = sums[0] / (double)block_count;
        picture->mean[1] = sums[1] / (double)block_count;
        picture->mean[2] = sums[2] / (double)block_count;
        picture->has_mean = 1;
      } else {
        for (j = 0; j < block_count; j++) {
          const unsigned char *pixel = picture->block_data[0] + j * 3;
          picture->lum0[j] = (299.0 * pixel[0] + 587.0 * pixel[1] + 114.0 * pixel[2]) / 1000.0;
          lum_sum += picture->lum0[j];
        }
      }
      picture->lum_mean0 = lum_sum / (double)block_count;
      picture->lum_var0 = 0.0;
      for (j = 0; j < block_count; j++) {
        double deviation = picture->lum0[j] - picture->lum_mean0;
        picture->lum_var0 += deviation * deviation;
      }
    }
  }
  return 0;
}

static long packed_similarity(PackedPicture *first, int first_orientation, PackedPicture *second,
                              double *lum_scratch) {
  Py_ssize_t first_len = first->block_len[first_orientation];
  Py_ssize_t second_len = second->block_len[0];
  Py_ssize_t count, i;
  const unsigned char *first_data;
  const unsigned char *second_data;
  const double *lum_first;
  const double *lum_second;
  double color_diff = 0.0, cov = 0.0, var_first = 0.0, var_second = 0.0;
  double lum_mean_first, lum_mean_second, color_sim, corr_sim, score;
  double weighted_diff = 0.0, weighted_sq_diff = 0.0, weight_sum = 0.0;
  long result;

  if (first_len != second_len || first_len == 0 || first_len % 3 != 0) {
    return -1;
  }
  first_data = first->block_data[first_orientation];
  second_data = second->block_data[0];
  if (first_data == NULL || second_data == NULL) {
    return -1;
  }
  if (memcmp(first_data, second_data, (size_t)first_len) == 0) {
    return 100;
  }
  count = first_len / 3;
  lum_second = second->lum0;
  if (lum_second == NULL || second->block_count0 != count) {
    return -1;
  }
  if (first_orientation == 0) {
    lum_first = first->lum0;
    lum_mean_first = first->lum_mean0;
    var_first = first->lum_var0;
    if (lum_first == NULL || first->block_count0 != count) {
      return -1;
    }
  } else {
    double sum = 0.0;
    for (i = 0; i < count; i++) {
      const unsigned char *pixel = first_data + i * 3;
      lum_scratch[i] = (299.0 * pixel[0] + 587.0 * pixel[1] + 114.0 * pixel[2]) / 1000.0;
      sum += lum_scratch[i];
    }
    lum_mean_first = sum / (double)count;
    var_first = 0.0;
    for (i = 0; i < count; i++) {
      double deviation = lum_scratch[i] - lum_mean_first;
      var_first += deviation * deviation;
    }
    lum_first = lum_scratch;
  }
  lum_mean_second = second->lum_mean0;
  var_second = second->lum_var0;

  for (i = 0; i < count; i++) {
    const unsigned char *pixel1 = first_data + i * 3;
    const unsigned char *pixel2 = second_data + i * 3;
    double block_diff = (double)(abs((int)pixel1[0] - (int)pixel2[0]) + abs((int)pixel1[1] - (int)pixel2[1]) +
                                 abs((int)pixel1[2] - (int)pixel2[2]));
    double deviation1 = lum_first[i] - lum_mean_first;
    double deviation2 = lum_second[i] - lum_mean_second;
    double salience1 = fabs(deviation1) * (1.0 / 255.0);
    double salience2 = fabs(deviation2) * (1.0 / 255.0);
    double salience = salience1 > salience2 ? salience1 : salience2;
    double weight = 0.001 + salience * salience;
    color_diff += block_diff;
    cov += deviation1 * deviation2;
    weighted_diff += block_diff * weight;
    weighted_sq_diff += block_diff * block_diff * weight;
    weight_sum += weight;
  }

  if (weight_sum > 0.0) {
    double weighted_mean = weighted_diff / weight_sum;
    double weighted_rms = sqrt(weighted_sq_diff / weight_sum);
    color_sim = 1.0 - (weighted_mean + 3.0 * weighted_rms) / (3.0 * 255.0);
  } else {
    color_sim = 1.0;
  }
  if (color_sim < 0.0) {
    color_sim = 0.0;
  } else if (color_sim > 1.0) {
    color_sim = 1.0;
  }
  if (var_first <= 1e-6 && var_second <= 1e-6) {
    corr_sim = color_diff <= 1e-9 ? 1.0 : 0.0;
  } else if (var_first <= 1e-6 || var_second <= 1e-6) {
    corr_sim = 0.0;
  } else {
    corr_sim = cov / sqrt(var_first * var_second);
    if (corr_sim < 0.0) {
      corr_sim = 0.0;
    } else if (corr_sim > 1.0) {
      corr_sim = 1.0;
    }
  }
  score = 0.55 * corr_sim + 0.45 * color_sim;
  result = (long)(score * 100.0 + 0.5);
  if (result < 0) {
    result = 0;
  } else if (result > 100) {
    result = 100;
  }
  return result;
}

static int packed_append_match(PyObject *results, long first_id, long second_id, long percentage) {
  PyObject *match = Py_BuildValue("(lll)", first_id, second_id, percentage);
  int result;
  if (match == NULL) {
    return -1;
  }
  result = PyList_Append(results, match);
  Py_DECREF(match);
  return result;
}

static double packed_now_seconds(void) {
#ifdef _WIN32
  static LARGE_INTEGER frequency;
  static int frequency_initialized = 0;
  LARGE_INTEGER counter;
  if (!frequency_initialized) {
    QueryPerformanceFrequency(&frequency);
    frequency_initialized = 1;
  }
  QueryPerformanceCounter(&counter);
  return (double)counter.QuadPart / (double)frequency.QuadPart;
#else
  struct timespec ts;
  clock_gettime(CLOCK_MONOTONIC, &ts);
  return (double)ts.tv_sec + (double)ts.tv_nsec / 1000000000.0;
#endif
}

/* Orientation slots compared per rotation mode: 0=off, 1=±90° (slots
 * 6/8 in 1-based orientation numbering), 2=up to 180° (true rotations
 * only), 3=all eight dihedral orientations. */
static const int packed_orientation_slots[4][8] = {
    {0, 0, 0, 0, 0, 0, 0, 0},
    {0, 5, 7, 0, 0, 0, 0, 0},
    {0, 2, 5, 7, 0, 0, 0, 0},
    {0, 1, 2, 3, 4, 5, 6, 7},
};
static const int packed_orientation_counts[4] = {1, 3, 4, 8};

static int packed_process_pair(PackedPicture *first, PackedPicture *second, int threshold, int rotation_mode,
                               double prefilter_limit_sum, int collect_stats, PyObject *results,
                               double *lum_scratch, unsigned long long *pairs_checked,
                               unsigned long long *prefiltered, unsigned long long *similarity_calls,
                               double *similarity_seconds) {
  int orientation_count =
      (rotation_mode >= 0 && rotation_mode <= 3) ? packed_orientation_counts[rotation_mode] : 1;
  int orientation_index;
  if (collect_stats) {
    (*pairs_checked)++;
  }
  if (first->is_ref && second->is_ref) {
    return 0;
  }
  if (rotation_mode == 0 && first->has_mean && second->has_mean) {
    double color_distance_sum = fabs(first->mean[0] - second->mean[0]) + fabs(first->mean[1] - second->mean[1]) +
                                fabs(first->mean[2] - second->mean[2]);
    if (color_distance_sum > prefilter_limit_sum) {
      if (collect_stats) {
        (*prefiltered)++;
      }
      return 0;
    }
  }
  for (orientation_index = 0; orientation_index < orientation_count; orientation_index++) {
    int orientation = packed_orientation_slots[rotation_mode][orientation_index];
    long percentage;
    if (collect_stats) {
      double started = packed_now_seconds();
      (*similarity_calls)++;
      percentage = packed_similarity(first, orientation, second, lum_scratch);
      *similarity_seconds += packed_now_seconds() - started;
    } else {
      percentage = packed_similarity(first, orientation, second, lum_scratch);
    }
    if (percentage >= 0 && percentage >= threshold) {
      return packed_append_match(results, first->id, second->id, percentage);
    }
  }
  return 0;
}

static int packed_check_pause(PyObject *pause_callback) {
  PyObject *result;
  if (pause_callback == Py_None || pause_callback == NULL) {
    return 0;
  }
  result = PyObject_CallNoArgs(pause_callback);
  if (result == NULL) {
    return -1;
  }
  Py_DECREF(result);
  return 0;
}

static PyObject *block_compare_packed(PyObject *self, PyObject *args) {
  PyObject *ref_obj, *other_obj, *rotation_obj, *pause_callback;
  int threshold, rotation_mode, collect_stats;
  int self_comparison;
  PackedGroup ref_group, other_group;
  PyObject *results = NULL;
  double *lum_scratch = NULL;
  unsigned long long pairs_checked = 0, prefiltered = 0, similarity_calls = 0;
  double similarity_seconds = 0.0, loop_seconds = 0.0;
  double prefilter_limit_sum;
  double loop_started = 0.0;
  Py_ssize_t i, j;
  Py_ssize_t pause_counter = 0;

  (void)self;
  if (!PyArg_ParseTuple(args, "OOiOiO", &ref_obj, &other_obj, &threshold, &rotation_obj, &collect_stats,
                        &pause_callback)) {
    return NULL;
  }
  /* Legacy True meant "all orientations"; keep accepting it. */
  if (PyBool_Check(rotation_obj)) {
    rotation_mode = (rotation_obj == Py_True) ? 3 : 0;
  } else if (PyLong_Check(rotation_obj)) {
    long value = PyLong_AsLong(rotation_obj);
    if (value == -1 && PyErr_Occurred()) {
      return NULL;
    }
    if (value < 0 || value > 3) {
      PyErr_SetString(PyExc_ValueError, "rotation mode must be between 0 and 3");
      return NULL;
    }
    rotation_mode = (int)value;
  } else {
    PyErr_SetString(PyExc_TypeError, "rotation mode must be an int or bool");
    return NULL;
  }
  prefilter_limit_sum = ((100.5 - (double)threshold) / 45.0 + 1e-9) * (255.0 * 3.0);
  if (pause_callback != Py_None && !PyCallable_Check(pause_callback)) {
    PyErr_SetString(PyExc_TypeError, "pause_callback must be callable or None");
    return NULL;
  }
  memset(&ref_group, 0, sizeof(ref_group));
  memset(&other_group, 0, sizeof(other_group));
  if (build_packed_group(ref_obj, rotation_mode, &ref_group) < 0) {
    return NULL;
  }
  self_comparison = other_obj == Py_None;
  if (!self_comparison && build_packed_group(other_obj, rotation_mode, &other_group) < 0) {
    free_packed_group(&ref_group);
    return NULL;
  }
  if (ref_group.max_block_count > other_group.max_block_count) {
    other_group.max_block_count = ref_group.max_block_count;
  }
  if (other_group.max_block_count > 0) {
    lum_scratch = (double *)PyMem_Malloc(sizeof(double) * (size_t)other_group.max_block_count);
    if (lum_scratch == NULL) {
      PyErr_NoMemory();
      goto fail;
    }
  }
  results = PyList_New(0);
  if (results == NULL) {
    goto fail;
  }
  if (collect_stats) {
    loop_started = packed_now_seconds();
  }
  if (self_comparison) {
    for (i = 0; i + 1 < ref_group.count; i++) {
      for (j = i + 1; j < ref_group.count; j++) {
        if (++pause_counter >= 8192) {
          pause_counter = 0;
          if (packed_check_pause(pause_callback) < 0) {
            goto fail;
          }
        }
        if (packed_process_pair(
                &ref_group.pictures[i], &ref_group.pictures[j], threshold, rotation_mode, prefilter_limit_sum,
                collect_stats, results, lum_scratch, &pairs_checked, &prefiltered, &similarity_calls,
                &similarity_seconds) < 0) {
          goto fail;
        }
      }
    }
  } else {
    for (i = 0; i < ref_group.count; i++) {
      for (j = 0; j < other_group.count; j++) {
        if (++pause_counter >= 8192) {
          pause_counter = 0;
          if (packed_check_pause(pause_callback) < 0) {
            goto fail;
          }
        }
        if (packed_process_pair(
                &ref_group.pictures[i], &other_group.pictures[j], threshold, rotation_mode, prefilter_limit_sum,
                collect_stats, results, lum_scratch, &pairs_checked, &prefiltered, &similarity_calls,
                &similarity_seconds) < 0) {
          goto fail;
        }
      }
    }
  }
  if (collect_stats) {
    loop_seconds = packed_now_seconds() - loop_started;
  }
  PyMem_Free(lum_scratch);
  free_packed_group(&ref_group);
  free_packed_group(&other_group);
  if (collect_stats) {
    PyObject *result = Py_BuildValue("(OKKKdd)", results, pairs_checked, prefiltered, similarity_calls,
                                     similarity_seconds, loop_seconds);
    Py_DECREF(results);
    return result;
  }
  return results;

fail:
  Py_XDECREF(results);
  PyMem_Free(lum_scratch);
  free_packed_group(&ref_group);
  free_packed_group(&other_group);
  return NULL;
}

PyDoc_STRVAR(block_avgdiff_doc,
             "Returns the average diff between first blocks and seconds.\n\
\n\
If the result surpasses limit, limit + 1 is returned, except if less than min_iterations\n\
iterations have been made in the blocks.\n");

static PyObject *block_avgdiff(PyObject *self, PyObject *args) {
  PyObject *first, *second;
  int limit, min_iterations;
  Py_ssize_t count;
  int sum, i, result;

  if (!PyArg_ParseTuple(args, "OOii", &first, &second, &limit,
                        &min_iterations)) {
    return NULL;
  }

  count = PySequence_Length(first);
  if (count != PySequence_Length(second)) {
    PyErr_SetString(DifferentBlockCountError, "");
    return NULL;
  }
  if (!count) {
    PyErr_SetString(NoBlocksError, "");
    return NULL;
  }

  sum = 0;
  for (i = 0; i < count; i++) {
    int iteration_count;
    PyObject *item1, *item2;

    iteration_count = i + 1;
    item1 = PySequence_ITEM(first, i);
    item2 = PySequence_ITEM(second, i);
    sum += diff(item1, item2);
    Py_DECREF(item1);
    Py_DECREF(item2);
    if ((sum > limit * iteration_count) &&
        (iteration_count >= min_iterations)) {
      return PyLong_FromLong(limit + 1);
    }
  }

  result = sum / count;
  if (!result && sum) {
    result = 1;
  }
  return PyLong_FromLong(result);
}

static PyMethodDef BlockMethods[] = {
    {"getblocks2", block_getblocks2, METH_VARARGS, block_getblocks2_doc},
    {"avgdiff", block_avgdiff, METH_VARARGS, block_avgdiff_doc},
    {"similarity", block_similarity, METH_VARARGS, block_similarity_doc},
    {"compare_packed", block_compare_packed, METH_VARARGS, block_compare_packed_doc},
    {NULL, NULL, 0, NULL} /* Sentinel */
};

static struct PyModuleDef BlockDef = {PyModuleDef_HEAD_INIT,
                                      "_block",
                                      NULL,
                                      -1,
                                      BlockMethods,
                                      NULL,
                                      NULL,
                                      NULL,
                                      NULL};

PyObject *PyInit__block(void) {
  PyObject *m = PyModule_Create(&BlockDef);
  if (m == NULL) {
    return NULL;
  }

  NoBlocksError = PyErr_NewException("_block.NoBlocksError", NULL, NULL);
  PyModule_AddObject(m, "NoBlocksError", NoBlocksError);
  DifferentBlockCountError =
      PyErr_NewException("_block.DifferentBlockCountError", NULL, NULL);
  PyModule_AddObject(m, "DifferentBlockCountError", DifferentBlockCountError);

  return m;
}
